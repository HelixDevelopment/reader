//go:build ignore

// widthprobe drives a REAL helix-server over HTTP and answers one question:
// does the server's vector search use the HNSW search width the operator
// configured (HELIX_AI_MEMORY_EF_SEARCH), or pgvector's compiled-in default?
//
// It seeds a deterministic fixture through PUT /v1/ai/memories, searches it
// through POST /v1/ai/memories/search, and compares the recall@k it gets back
// with two controls measured directly in PostgreSQL on the same rows: the index
// search at the default width and the index search at the configured width.
// Ground truth is an exhaustive scan (index scans disabled on that session).
//
// The controls make the verdict non-blind: the run refuses to conclude anything
// when the two widths do not separate on this fixture, because then recall
// cannot tell them apart. Exit codes: 0 WIDTH_APPLIED, 1 WIDTH_IGNORED,
// 3 INCONCLUSIVE, 2 harness error.
//
// Build from the server module: go build -o widthprobe internal/aimemory/widthprobe/probe.go
package main

import (
	"bytes"
	"context"
	"database/sql"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"math"
	"net/http"
	"os"
	"strconv"
	"strings"
	"sync"
	"time"

	_ "github.com/jackc/pgx/v5/stdlib"
)

const scope = "widthprobe"

func matrix(n, dim int, seed uint64) [][]float32 {
	out := make([][]float32, 0, n)
	state := seed
	next := func() float64 {
		state ^= state >> 12
		state ^= state << 25
		state ^= state >> 27
		return float64(state>>11) / float64(uint64(1)<<53)
	}
	for i := 0; i < n; i++ {
		v := make([]float32, dim)
		var norm float64
		for d := 0; d < dim; d++ {
			x := next()*2 - 1
			v[d] = float32(x)
			norm += x * x
		}
		norm = math.Sqrt(norm)
		for d := range v {
			v[d] = float32(float64(v[d]) / norm)
		}
		out = append(out, v)
	}
	return out
}

func literal(v []float32) string {
	parts := make([]string, len(v))
	for i, x := range v {
		parts[i] = strconv.FormatFloat(float64(x), 'g', -1, 32)
	}
	return "[" + strings.Join(parts, ",") + "]"
}

type probe struct {
	base, token string
	client      *http.Client
}

func (p probe) do(ctx context.Context, method, path string, body any, out any) error {
	payload, err := json.Marshal(body)
	if err != nil {
		return err
	}
	req, err := http.NewRequestWithContext(ctx, method, p.base+path, bytes.NewReader(payload))
	if err != nil {
		return err
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Authorization", "Bearer "+p.token)
	resp, err := p.client.Do(req)
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	raw, _ := io.ReadAll(io.LimitReader(resp.Body, 4<<20))
	if resp.StatusCode != http.StatusOK {
		return fmt.Errorf("%s %s: HTTP %d: %s", method, path, resp.StatusCode, strings.TrimSpace(string(raw)))
	}
	if out != nil {
		return json.Unmarshal(raw, out)
	}
	return nil
}

func overlap(a, b []string) int {
	set := map[string]bool{}
	for _, x := range a {
		set[x] = true
	}
	n := 0
	for _, x := range b {
		if set[x] {
			n++
		}
	}
	return n
}

func ids(rows *sql.Rows) ([]string, error) {
	defer rows.Close()
	var out []string
	for rows.Next() {
		var id string
		if err := rows.Scan(&id); err != nil {
			return nil, err
		}
		out = append(out, id)
	}
	return out, rows.Err()
}

func main() {
	base := flag.String("server", "http://127.0.0.1:18080", "helix-server base URL")
	dsn := flag.String("dsn", "", "PostgreSQL DSN of the same database the server uses")
	token := flag.String("token", "", "admin bearer token")
	rows := flag.Int("rows", 50000, "fixture rows (the planner chooses the HNSW index only at this order of size, see docs/scalability-review.md)")
	dims := flag.Int("dims", 384, "embedding dimensions (must match HELIX_EMBEDDING_DIMENSIONS)")
	queries := flag.Int("queries", 100, "query vectors")
	k := flag.Int("k", 10, "neighbours per query")
	width := flag.Int("width", 400, "the ef_search value the server was configured with")
	defaultWidth := flag.Int("default-width", 40, "pgvector's default ef_search, read back from the database")
	minGap := flag.Float64("min-gap", 0.15, "the two control recalls must differ by at least this much")
	tolerance := flag.Float64("tolerance", 0.05, "HTTP recall must be within this of one control")
	flag.Parse()
	fail := func(format string, args ...any) {
		fmt.Fprintf(os.Stderr, "widthprobe: "+format+"\n", args...)
		os.Exit(2)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Minute)
	defer cancel()
	db, err := sql.Open("pgx", *dsn)
	if err != nil {
		fail("open: %v", err)
	}
	defer db.Close()
	p := probe{base: strings.TrimRight(*base, "/"), token: *token, client: &http.Client{Timeout: 30 * time.Second}}

	data := matrix(*rows, *dims, 0x48524430323701)
	created := time.Date(2026, 11, 30, 0, 0, 0, 0, time.UTC)
	work := make(chan int)
	var wg sync.WaitGroup
	var once sync.Once
	var seedErr error
	for w := 0; w < 8; w++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for i := range work {
				body := map[string]any{
					"record":    map[string]any{"id": fmt.Sprintf("r%06d", i), "scope": scope, "kind": "note", "content": fmt.Sprintf("row %d", i), "model": "widthprobe", "created_at": created},
					"embedding": data[i],
				}
				if err := p.do(ctx, http.MethodPut, "/v1/ai/memories", body, nil); err != nil {
					once.Do(func() { seedErr = err })
				}
			}
		}()
	}
	for i := range data {
		work <- i
	}
	close(work)
	wg.Wait()
	if seedErr != nil {
		fail("seed through HTTP: %v", seedErr)
	}
	var stored int
	if err := db.QueryRowContext(ctx, "SELECT count(*) FROM ai_memories WHERE scope=$1", scope).Scan(&stored); err != nil || stored != *rows {
		fail("stored rows %d (err %v), want %d: the seed did not reach this database", stored, err, *rows)
	}
	if _, err := db.ExecContext(ctx, "ANALYZE ai_memories"); err != nil {
		fail("analyze: %v", err)
	}

	// Each control runs on one pinned connection so the session settings hold.
	session := func(settings ...string) (*sql.Conn, error) {
		conn, err := db.Conn(ctx)
		if err != nil {
			return nil, err
		}
		// pgvector registers hnsw.ef_search when its library loads, which a
		// fresh session has not done yet.
		if _, err := conn.ExecContext(ctx, "SELECT '[1]'::vector"); err != nil {
			conn.Close()
			return nil, fmt.Errorf("load vector: %w", err)
		}
		for _, s := range settings {
			if _, err := conn.ExecContext(ctx, s); err != nil {
				conn.Close()
				return nil, fmt.Errorf("%s: %w", s, err)
			}
		}
		return conn, nil
	}
	exact, err := session("SET enable_indexscan=off", "SET enable_bitmapscan=off")
	if err != nil {
		fail("exact session: %v", err)
	}
	defer exact.Close()
	var reportedDefault string
	low, err := session()
	if err != nil {
		fail("default session: %v", err)
	}
	defer low.Close()
	if err := low.QueryRowContext(ctx, "SHOW hnsw.ef_search").Scan(&reportedDefault); err != nil || reportedDefault != strconv.Itoa(*defaultWidth) {
		fail("database default hnsw.ef_search is %q (err %v), expected %d", reportedDefault, err, *defaultWidth)
	}
	high, err := session(fmt.Sprintf("SET hnsw.ef_search=%d", *width))
	if err != nil {
		fail("width session: %v", err)
	}
	defer high.Close()
	const annSQL = `SELECT id FROM ai_memories WHERE scope=$1 ORDER BY embedding <=> $2::vector LIMIT $3`
	var planText string
	planRows, err := high.QueryContext(ctx, "EXPLAIN "+annSQL, scope, literal(data[0]), *k)
	if err != nil {
		fail("explain: %v", err)
	}
	lines, err := ids(planRows)
	if err != nil {
		fail("explain: %v", err)
	}
	planText = strings.Join(lines, "\n")
	if !strings.Contains(planText, "ai_memories_embedding") {
		fail("control query does not use the HNSW index, so it cannot stand for the index path:\n%s", planText)
	}

	q := matrix(*queries, *dims, 0x48524430323702)
	var matchHTTP, matchLow, matchHigh int
	for _, v := range q {
		lit := literal(v)
		truthRows, err := exact.QueryContext(ctx, `SELECT id FROM ai_memories WHERE scope=$1 ORDER BY embedding <=> $2::vector, id LIMIT $3`, scope, lit, *k)
		if err != nil {
			fail("exact: %v", err)
		}
		truth, err := ids(truthRows)
		if err != nil || len(truth) != *k {
			fail("exact returned %d rows (err %v)", len(truth), err)
		}
		for _, c := range []struct {
			conn *sql.Conn
			n    *int
		}{{low, &matchLow}, {high, &matchHigh}} {
			r, err := c.conn.QueryContext(ctx, annSQL, scope, lit, *k)
			if err != nil {
				fail("control: %v", err)
			}
			got, err := ids(r)
			if err != nil {
				fail("control: %v", err)
			}
			*c.n += overlap(truth, got)
		}
		var resp struct {
			Results []struct {
				Record struct {
					ID string `json:"id"`
				} `json:"record"`
			} `json:"results"`
		}
		if err := p.do(ctx, http.MethodPost, "/v1/ai/memories/search", map[string]any{"scope": scope, "embedding": v, "limit": *k}, &resp); err != nil {
			fail("HTTP search: %v", err)
		}
		got := make([]string, 0, len(resp.Results))
		for _, r := range resp.Results {
			got = append(got, r.Record.ID)
		}
		matchHTTP += overlap(truth, got)
	}
	total := float64(*queries * *k)
	recallHTTP, recallLow, recallHigh := float64(matchHTTP)/total, float64(matchLow)/total, float64(matchHigh)/total
	verdict, code := "INCONCLUSIVE", 3
	switch {
	case recallHigh-recallLow < *minGap:
		verdict = "INCONCLUSIVE"
	case math.Abs(recallHTTP-recallHigh) <= *tolerance:
		verdict, code = "WIDTH_APPLIED", 0
	case math.Abs(recallHTTP-recallLow) <= *tolerance:
		verdict, code = "WIDTH_IGNORED", 1
	}
	round := func(x float64) float64 { return math.Round(x*10000) / 10000 }
	out, _ := json.MarshalIndent(map[string]any{
		"probe":                     "hrd027_ai_memory_search_width",
		"rows":                      *rows,
		"dims":                      *dims,
		"queries":                   *queries,
		"k":                         *k,
		"configured_width":          *width,
		"database_default_width":    *defaultWidth,
		"recall_http":               round(recallHTTP),
		"recall_control_default":    round(recallLow),
		"recall_control_configured": round(recallHigh),
		"min_gap":                   *minGap,
		"tolerance":                 *tolerance,
		"verdict":                   verdict,
		"time":                      time.Now().UTC().Format(time.RFC3339),
	}, "", "  ")
	fmt.Println(string(out))
	os.Exit(code)
}
