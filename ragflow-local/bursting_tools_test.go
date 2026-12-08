package component

import (
	"context"
	"testing"
)

func TestBurstingToolsRequireConfiguredCanvasOwner(t *testing.T) {
	ctx := context.Background()
	t.Setenv("BURSTING_DATAFRAME_CANVAS_ID", "")
	if len(burstingTools(WithBurstingWorkflow(ctx, "selected", "owner", "owner"))) != 0 {
		t.Fatal("tools enabled without a configured canvas")
	}

	t.Setenv("BURSTING_DATAFRAME_CANVAS_ID", "selected")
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
			run := WithBurstingWorkflow(ctx, tc.canvas, tc.caller, "owner")
			if got := len(burstingTools(run)); got != tc.count {
				t.Fatalf("got %d tools, want %d", got, tc.count)
			}
		})
	}
}
