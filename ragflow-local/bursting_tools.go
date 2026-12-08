package component

import (
	"context"
	"encoding/json"
	"errors"
	"os"
	"os/exec"
	"strings"
	"time"

	einotool "github.com/cloudwego/eino/components/tool"
	"github.com/cloudwego/eino/schema"
)

type burstingWorkflowKey struct{}

// WithBurstingWorkflow is called after the service has authenticated the
// caller and loaded the selected canvas. DSL values cannot grant tool access.
func WithBurstingWorkflow(ctx context.Context, canvasID, callerID, ownerID string) context.Context {
	if callerID != "" && callerID == ownerID && canvasID != "" && canvasID == os.Getenv("BURSTING_DATAFRAME_CANVAS_ID") {
		return context.WithValue(ctx, burstingWorkflowKey{}, true)
	}
	return ctx
}

type burstingTool struct {
	name   string
	desc   string
	params map[string]*schema.ParameterInfo
}

func burstingWorkflowEnabled(ctx context.Context) bool {
	enabled, _ := ctx.Value(burstingWorkflowKey{}).(bool)
	return enabled
}

func burstingTools(ctx context.Context) []einotool.BaseTool {
	if !burstingWorkflowEnabled(ctx) {
		return nil
	}
	csv := &schema.ParameterInfo{Type: schema.String, Desc: "Exact CSV basename from list_csvs.", Required: true}
	code := &schema.ParameterInfo{Type: schema.String, Desc: "Python source. Print only the aggregate results needed for the question.", Required: true}
	return []einotool.BaseTool{
		&burstingTool{"list_csvs", "List CSV filenames staged on the Bursting worker.", map[string]*schema.ParameterInfo{}},
		&burstingTool{"inspect_csv", "Get a CSV's row count, column names and inferred types.", map[string]*schema.ParameterInfo{"csv": csv}},
		&burstingTool{"run_python", "Execute Python in a fresh isolated process with the selected dataframe as df and pandas as pd. Read stdout and check ok before reporting results.", map[string]*schema.ParameterInfo{"csv": csv, "code": code}},
	}
}

func (t *burstingTool) Info(_ context.Context) (*schema.ToolInfo, error) {
	return &schema.ToolInfo{Name: t.name, Desc: t.desc, ParamsOneOf: schema.NewParamsOneOfByParams(t.params)}, nil
}

var burstingExecution = make(chan struct{}, 1)

func (t *burstingTool) InvokableRun(ctx context.Context, arguments string, _ ...einotool.Option) (string, error) {
	if len(arguments) > 384*1024 {
		return `{"ok":false,"error":"Tool arguments exceed the input limit."}`, nil
	}
	if arguments == "" && t.name == "list_csvs" {
		arguments = "{}"
	}

	ctx, cancel := context.WithTimeout(ctx, 35*time.Second)
	defer cancel()
	select {
	case burstingExecution <- struct{}{}:
		defer func() { <-burstingExecution }()
	case <-ctx.Done():
		return `{"ok":false,"error":"The Python bridge is busy. Try again."}`, nil
	}

	const host = "/burst-host-usr"
	const python = "/share/apps/pyenv/py3.9"
	cmd := exec.CommandContext(ctx, host+"/lib64/ld-linux-x86-64.so.2",
		"--library-path", host+"/lib64:"+python+"/lib",
		python+"/bin/python3.9", "-I", "-B", "/burst-analysis/bridge.py",
		"--host-usr", host, "--data-dir", "/burst-analysis/input",
		"--python-env", "/burst-analysis/venv", "--tool", t.name)
	cmd.Dir = "/tmp"
	cmd.Env = []string{"LANG=C.UTF-8", "TMPDIR=/tmp"}
	cmd.Stdin = strings.NewReader(arguments)
	cmd.WaitDelay = time.Second

	output, err := cmd.Output()
	var exit *exec.ExitError
	if (err == nil || errors.As(err, &exit)) && len(output) <= 384*1024 && json.Valid(output) {
		return strings.TrimSpace(string(output)), nil
	}
	if ctx.Err() != nil {
		return `{"ok":false,"error":"The local Python tool timed out or was canceled."}`, nil
	}
	return `{"ok":false,"error":"The local Python bridge did not return a result. Check the Bursting deployment."}`, nil
}
