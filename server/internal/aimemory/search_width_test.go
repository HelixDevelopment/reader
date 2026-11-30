package aimemory

import (
	"context"
	"database/sql"
	"fmt"
	"math"
	"net/url"
	"os"
	"sort"
	"strings"
	"testing"
	"time"
)

// HRD-027: Search ran at pgvector's compiled-in hnsw.ef_search (40) because no
// part of the product could set it. These tests pin the three properties of the
// fix: the width is validated before dialing, a configured width is the width
// the index search actually runs at (measured by recall, not by reading a
// field back), and the setting never leaks onto a pooled connection that other
// statements reuse.

func TestNewPostgresRejectsSearchWidthBeforeDialing(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	for _, width := range []int{-1, 1001, 100000} {
		t.Run(fmt.Sprint(width), func(t *testing.T) {
			memory, err := NewPostgres(ctx, "postgres://unreachable.invalid:5432/none", 3, WithSearchWidth(width))
			if err == nil {
				memory.Close()
				t.Fatal("invalid search width accepted")
			}
			if !strings.Contains(err.Error(), "search width") {
				t.Fatalf("rejected for the wrong reason: %v", err)
			}
		})
	}
	for _, width := range []int{0, 1, 40, 1000} {
		t.Run(fmt.Sprint("valid ", width), func(t *testing.T) {
			settings := defaultPoolSettings()
			WithSearchWidth(width)(&settings)
			if err := settings.validate(); err != nil {
				t.Fatalf("width %d rejected: %v", width, err)
			}
			if settings.searchWidth != width {
				t.Fatalf("width %d stored as %d", width, settings.searchWidth)
			}
		})
	}
}

// widthDSN points the store at a private schema (the shared database may hold
// ai_memories at another dimension) and disables sequential scans on the
// store's own sessions, so a few thousand rows exercise the HNSW index the way
// a large production table does. Without that the planner picks an exact scan
// at this size (a sequential scan, or the scope index followed by a sort) and
// recall is 1.0 at every width, which would make this test blind.
func widthDSN(t *testing.T, base, schema string) string {
	t.Helper()
	u, err := url.Parse(base)
	if err != nil {
		t.Fatalf("HELIX_TEST_POSTGRES_DSN is not a URL: %v", err)
	}
	q := u.Query()
	q.Set("search_path", schema+",public")
	q.Set("options", "-c enable_seqscan=off -c enable_sort=off")
	// Encode spaces as %20: pgx reads the options value literally and would
	// see "+enable_seqscan" if they were form-encoded as "+".
	u.RawQuery = strings.ReplaceAll(q.Encode(), "+", "%20")
	return u.String()
}

func cosineTop(data [][]float32, query []float32, k int) []string {
	type scored struct {
		id   string
		dist float64
	}
	all := make([]scored, len(data))
	for i, v := range data {
		var dot float64
		for d := range v {
			dot += float64(v[d]) * float64(query[d])
		}
		all[i] = scored{fmt.Sprintf("w%05d", i), 1 - dot}
	}
	sort.Slice(all, func(a, b int) bool {
		if all[a].dist != all[b].dist {
			return all[a].dist < all[b].dist
		}
		return all[a].id < all[b].id
	})
	out := make([]string, k)
	for i := range out {
		out[i] = all[i].id
	}
	return out
}

func TestLiveSearchWidthApplied(t *testing.T) {
	base := os.Getenv("HELIX_TEST_POSTGRES_DSN")
	if base == "" {
		t.Skip("HELIX_TEST_POSTGRES_DSN is not configured")
	}
	const (
		rows, dims, queries, k = 3000, 384, 60, 10
		wide                   = 400
	)
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Minute)
	defer cancel()
	schema := fmt.Sprintf("hrd027_width_%d", os.Getpid())
	admin, err := sql.Open("pgx", base)
	if err != nil {
		t.Fatal(err)
	}
	defer admin.Close()
	if _, err := admin.ExecContext(ctx, "CREATE SCHEMA "+schema); err != nil {
		t.Fatal(err)
	}
	defer func() {
		_, _ = admin.ExecContext(context.Background(), "DROP SCHEMA IF EXISTS "+schema+" CASCADE")
	}()
	dsn := widthDSN(t, base, schema)

	narrow, err := NewPostgres(ctx, dsn, dims)
	if err != nil {
		t.Fatal(err)
	}
	defer narrow.Close()
	widened, err := NewPostgres(ctx, dsn, dims, WithSearchWidth(wide))
	if err != nil {
		t.Fatal(err)
	}
	defer widened.Close()
	// One connection, so the statement after Search is guaranteed to run on the
	// very session Search used.
	single, err := NewPostgres(ctx, dsn, dims, WithPool(1, 1, time.Minute), WithSearchWidth(wide))
	if err != nil {
		t.Fatal(err)
	}
	defer single.Close()

	data := benchMatrix(rows, dims, 0x48524430323703)
	created := time.Date(2026, 11, 30, 0, 0, 0, 0, time.UTC)
	for i, v := range data {
		record := Record{ID: fmt.Sprintf("w%05d", i), Scope: "width", Kind: "note", Content: "row", Model: "width-test", CreatedAt: created}
		if _, err := narrow.Put(ctx, record, v); err != nil {
			t.Fatal(err)
		}
	}
	recall := func(memory *Postgres) float64 {
		t.Helper()
		matched := 0
		for _, q := range benchMatrix(queries, dims, 0x48524430323704) {
			truth := cosineTop(data, q, k)
			results, err := memory.Search(ctx, "width", q, k)
			if err != nil {
				t.Fatal(err)
			}
			got := map[string]bool{}
			for _, r := range results {
				got[r.Record.ID] = true
			}
			for _, id := range truth {
				if got[id] {
					matched++
				}
			}
		}
		return float64(matched) / float64(queries*k)
	}
	low := recall(narrow)
	high := recall(widened)
	t.Logf("recall@%d over %d queries at %d rows x %d dims: default width %.4f, width %d %.4f", k, queries, rows, dims, low, wide, high)
	if low > 0.85 {
		t.Fatalf("default-width recall is %.4f: the fixture does not stress the index, so it cannot show whether the width is applied", low)
	}
	if high-low < 0.15 {
		t.Fatalf("recall at width %d (%.4f) is not clearly above the default width (%.4f): the configured search width is not reaching the index scan", wide, high, low)
	}
	if math.Abs(recall(single)-high) > 0.05 {
		t.Fatalf("a one-connection store with the same width disagrees with the pooled one")
	}
	var after string
	if err := single.db.QueryRowContext(ctx, "SHOW hnsw.ef_search").Scan(&after); err != nil {
		t.Fatal(err)
	}
	if after != "40" {
		t.Fatalf("after Search the reused session reports hnsw.ef_search=%s: the width leaked out of the search transaction", after)
	}
}
