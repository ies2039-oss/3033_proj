package component

import (
	"context"
	"encoding/json"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"

	einotool "github.com/cloudwego/eino/components/tool"
	"github.com/cloudwego/eino/schema"
)

type dataframeWorkflowKey struct{}

// WithDataframeWorkflow is called after the service has authenticated the
// caller and loaded the selected canvas. DSL values cannot grant tool access.
func WithDataframeWorkflow(ctx context.Context, canvasID, callerID, ownerID string) context.Context {
	runner := os.Getenv("RAGFLOW_DATAFRAME_RUNNER")
	if callerID != "" && callerID == ownerID && canvasID != "" && canvasID == os.Getenv("RAGFLOW_DATAFRAME_CANVAS_ID") && filepath.IsAbs(runner) {
		return context.WithValue(ctx, dataframeWorkflowKey{}, runner)
	}
	return ctx
}

type dataframeTool struct {
	name   string
	desc   string
	params map[string]*schema.ParameterInfo
	runner string
}

func dataframeWorkflowEnabled(ctx context.Context) bool {
	return dataframeRunner(ctx) != ""
}

func dataframeRunner(ctx context.Context) string {
	runner, _ := ctx.Value(dataframeWorkflowKey{}).(string)
	return runner
}

func dataframeTools(ctx context.Context) []einotool.BaseTool {
	runner := dataframeRunner(ctx)
	if runner == "" {
		return nil
	}
	csv := &schema.ParameterInfo{Type: schema.String, Desc: "Exact CSV basename from list_csvs.", Required: true}
	code := &schema.ParameterInfo{Type: schema.String, Desc: "Python source. Print only the aggregate results needed for the question.", Required: true}
	return []einotool.BaseTool{
		&dataframeTool{"list_csvs", "List CSV filenames available in the analysis directory.", map[string]*schema.ParameterInfo{}, runner},
		&dataframeTool{"inspect_csv", "Get a CSV's row count, column names and inferred types.", map[string]*schema.ParameterInfo{"csv": csv}, runner},
		&dataframeTool{"run_python", "Execute Python in a fresh isolated process with the selected dataframe as df and pandas as pd. Read stdout and check ok before reporting results.", map[string]*schema.ParameterInfo{"csv": csv, "code": code}, runner},
	}
}

func (t *dataframeTool) Info(_ context.Context) (*schema.ToolInfo, error) {
	return &schema.ToolInfo{Name: t.name, Desc: t.desc, ParamsOneOf: schema.NewParamsOneOfByParams(t.params)}, nil
}

var dataframeExecution = make(chan struct{}, 1)

func (t *dataframeTool) InvokableRun(ctx context.Context, arguments string, _ ...einotool.Option) (string, error) {
	if len(arguments) > 384*1024 {
		return `{"ok":false,"error":"Tool arguments exceed the input limit."}`, nil
	}
	if arguments == "" && t.name == "list_csvs" {
		arguments = "{}"
	}

	ctx, cancel := context.WithTimeout(ctx, 35*time.Second)
	defer cancel()
	select {
	case dataframeExecution <- struct{}{}:
		defer func() { <-dataframeExecution }()
	case <-ctx.Done():
		return `{"ok":false,"error":"The Python bridge is busy. Try again."}`, nil
	}

	cmd := exec.CommandContext(ctx, t.runner, t.name)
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
	return `{"ok":false,"error":"The local Python bridge did not return a result. Check the configured dataframe runner."}`, nil
}
