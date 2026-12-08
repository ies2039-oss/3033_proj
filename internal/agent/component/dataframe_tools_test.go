package component

import (
	"context"
	"os"
	"path/filepath"
	"runtime"
	"testing"
)

func TestDataframeToolsRequireConfiguredCanvasOwner(t *testing.T) {
	ctx := context.Background()
	t.Setenv("RAGFLOW_DATAFRAME_RUNNER", "/burst-analysis/run-tool")
	t.Setenv("RAGFLOW_DATAFRAME_CANVAS_ID", "")
	if len(dataframeTools(WithDataframeWorkflow(ctx, "selected", "owner", "owner"))) != 0 {
		t.Fatal("tools enabled without a configured canvas")
	}

	t.Setenv("RAGFLOW_DATAFRAME_CANVAS_ID", "selected")
	for _, runner := range []string{"", "relative-runner"} {
		t.Setenv("RAGFLOW_DATAFRAME_RUNNER", runner)
		if len(dataframeTools(WithDataframeWorkflow(ctx, "selected", "owner", "owner"))) != 0 {
			t.Fatal("tools enabled without an absolute runner path")
		}
	}
	t.Setenv("RAGFLOW_DATAFRAME_RUNNER", "/burst-analysis/run-tool")
	for _, tc := range []struct {
		name   string
		canvas string
		caller string
		count  int
	}{
		{"owner in selected canvas", "selected", "owner", 3},
		{"owner in another canvas", "other", "owner", 0},
		{"different caller", "selected", "other", 0},
		{"anonymous caller", "selected", "", 0},
	} {
		t.Run(tc.name, func(t *testing.T) {
			run := WithDataframeWorkflow(ctx, tc.canvas, tc.caller, "owner")
			if got := len(dataframeTools(run)); got != tc.count {
				t.Fatalf("got %d tools, want %d", got, tc.count)
			}
		})
	}
}

func TestDataframeToolRunnerProtocol(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("the deployment runner uses a POSIX executable")
	}

	runner := filepath.Join(t.TempDir(), "runner")
	script := `#!/bin/sh
IFS= read -r request || :
if [ "$1" = "inspect_csv" ] && [ "$request" = '{"csv":"example.csv"}' ]; then
	printf '%s\n' '{"ok":true}'
else
	printf '%s\n' '{"ok":false,"error":"unexpected request"}'
	exit 1
fi
`
	if err := os.WriteFile(runner, []byte(script), 0700); err != nil {
		t.Fatal(err)
	}
	tool := &dataframeTool{name: "inspect_csv", runner: runner}
	result, err := tool.InvokableRun(context.Background(), `{"csv":"example.csv"}`)
	if err != nil || result != `{"ok":true}` {
		t.Fatalf("runner returned %q, %v", result, err)
	}
	result, err = tool.InvokableRun(context.Background(), `{}`)
	if err != nil || result != `{"ok":false,"error":"unexpected request"}` {
		t.Fatalf("bridge error returned %q, %v", result, err)
	}
}
