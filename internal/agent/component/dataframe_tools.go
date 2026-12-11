package component

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"image/png"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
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
	canvasIDs, configured := os.LookupEnv("RAGFLOW_DATAFRAME_CANVAS_IDS")
	if !configured {
		canvasIDs = os.Getenv("RAGFLOW_DATAFRAME_CANVAS_ID")
	}
	if callerID != "" && callerID == ownerID && canvasID != "" &&
		slices.Contains(strings.Split(canvasIDs, ","), canvasID) && filepath.IsAbs(runner) {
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
		&dataframeTool{"run_python", "Execute Python in a fresh isolated process with the selected dataframe as df and pandas as pd. For a requested plot, use matplotlib and call save_plot(fig) once on a small figure. Check ok, stdout and any plot_error before reporting results.", map[string]*schema.ParameterInfo{"csv": csv, "code": code}, runner},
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
		if t.name == "run_python" && bytes.Contains(output, []byte(`"plot_png_base64"`)) {
			return dataframePlotResult(ctx, output)
		}
		return strings.TrimSpace(string(output)), nil
	}
	if ctx.Err() != nil {
		return `{"ok":false,"error":"The local Python tool timed out or was canceled."}`, nil
	}
	return `{"ok":false,"error":"The local Python bridge did not return a result. Check the configured dataframe runner."}`, nil
}

func dataframePlotResult(ctx context.Context, output []byte) (string, error) {
	var result map[string]any
	if err := json.Unmarshal(output, &result); err != nil || result == nil {
		return `{"ok":false,"error":"The local Python bridge returned an invalid plot result."}`, nil
	}
	encoded, _ := result["plot_png_base64"].(string)
	delete(result, "plot_png_base64")
	if ok, _ := result["ok"].(bool); ok && encoded != "" {
		data, err := base64.StdEncoding.DecodeString(encoded)
		if err != nil || !validDataframePNG(data) {
			result["plot_error"] = "The plot must be a valid PNG at most 64 KiB and 2000 by 2000 pixels."
		} else {
			result["_ARTIFACTS"] = []any{map[string]any{
				"name": "dataframe-plot.png", "mime_type": "image/png",
				"size": len(data), "content_b64": encoded,
			}}
			attachCodeExecArtifacts(ctx, result)
			if _, published := result["_ARTIFACTS"].([]map[string]any); !published {
				delete(result, "_ARTIFACTS")
				result["plot_error"] = "The plot could not be saved to RAGFlow artifact storage."
			}
		}
	}
	serialized, err := json.Marshal(result)
	return string(serialized), err
}

func validDataframePNG(data []byte) bool {
	if len(data) > 64*1024 {
		return false
	}
	configuration, err := png.DecodeConfig(bytes.NewReader(data))
	if err != nil || configuration.Width > 2000 || configuration.Height > 2000 {
		return false
	}
	_, err = png.Decode(bytes.NewReader(data))
	return err == nil
}
