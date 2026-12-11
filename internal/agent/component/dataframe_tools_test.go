package component

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"image"
	"image/png"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"

	"github.com/cloudwego/eino/schema"

	"ragflow/internal/storage"
)

func TestDataframeToolsRequireConfiguredCanvasOwner(t *testing.T) {
	ctx := context.Background()
	t.Setenv("RAGFLOW_DATAFRAME_CANVAS_IDS", "")
	if err := os.Unsetenv("RAGFLOW_DATAFRAME_CANVAS_IDS"); err != nil {
		t.Fatal(err)
	}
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

func TestDataframeWorkflowAllowlist(t *testing.T) {
	t.Setenv("RAGFLOW_DATAFRAME_RUNNER", "/burst-analysis/run-tool")
	t.Setenv("RAGFLOW_DATAFRAME_CANVAS_ID", "legacy")
	t.Setenv("RAGFLOW_DATAFRAME_CANVAS_IDS", "with-rag,without-rag")
	for _, tc := range []struct {
		canvas, caller string
		enabled        bool
	}{
		{"with-rag", "owner", true},
		{"without-rag", "owner", true},
		{"without-rag", "other", false},
		{"with", "owner", false},
		{"legacy", "owner", false},
		{"", "owner", false},
	} {
		ctx := WithDataframeWorkflow(t.Context(), tc.canvas, tc.caller, "owner")
		if got := dataframeWorkflowEnabled(ctx); got != tc.enabled {
			t.Errorf("canvas %q, caller %q: enabled = %t, want %t", tc.canvas, tc.caller, got, tc.enabled)
		}
	}
	t.Setenv("RAGFLOW_DATAFRAME_CANVAS_IDS", "")
	if dataframeWorkflowEnabled(WithDataframeWorkflow(t.Context(), "legacy", "owner", "owner")) {
		t.Fatal("an empty allowlist must disable the runner even when the legacy variable is set")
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

func TestDataframePlotResultPublishesOnlyValidPNG(t *testing.T) {
	factory := storage.GetStorageFactory()
	previous := factory.GetStorage()
	files := storage.NewMemoryStorage()
	factory.SetStorage(files)
	t.Cleanup(func() { factory.SetStorage(previous) })
	var pngBytes bytes.Buffer
	if err := png.Encode(&pngBytes, image.NewRGBA(image.Rect(0, 0, 2, 2))); err != nil {
		t.Fatal(err)
	}
	ctx := context.Background()
	for _, tc := range []struct {
		name  string
		image []byte
		valid bool
	}{
		{"valid plot", pngBytes.Bytes(), true},
		{"truncated PNG", pngBytes.Bytes()[:30], false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			encoded := base64.StdEncoding.EncodeToString(tc.image)
			response, err := dataframePlotResult(ctx, []byte(`{"ok":true,"stdout":"330","plot_png_base64":"`+encoded+`"}`))
			if err != nil {
				t.Fatal(err)
			}
			var result struct {
				Stdout    string `json:"stdout"`
				PlotError string `json:"plot_error"`
				Artifacts []struct {
					URL string `json:"url"`
				} `json:"_ARTIFACTS"`
			}
			if err := json.Unmarshal([]byte(response), &result); err != nil {
				t.Fatal(err)
			}
			if strings.Contains(response, encoded) || result.Stdout != "330" {
				t.Fatalf("unexpected model-visible result: %s", response)
			}
			if !tc.valid {
				if result.PlotError == "" || len(result.Artifacts) != 0 {
					t.Fatalf("invalid plot was not rejected: %s", response)
				}
				return
			}
			if result.PlotError != "" || len(result.Artifacts) != 1 {
				t.Fatalf("plot was not attached: %s", response)
			}
			entries := extractArtifactsFromToolMessage(&schema.Message{Role: schema.Tool, Content: response})
			if !strings.Contains(formatArtifactMarkdown(entries, ""), "![dataframe-plot.png]") {
				t.Fatalf("plot was not formatted for the chat: %s", response)
			}
			key := strings.SplitN(filepath.Base(result.Artifacts[0].URL), "?", 2)[0]
			stored, err := files.Get(ctx, codeExecArtifactBucket(), key)
			if err != nil || !bytes.Equal(stored, tc.image) {
				t.Fatalf("wrong stored image: %v", err)
			}
		})
	}
}
