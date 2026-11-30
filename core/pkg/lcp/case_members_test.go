package lcp

import (
	"encoding/json"
	"errors"
	"fmt"
	"reflect"
	"regexp"
	"sort"
	"strings"
	"testing"
)

// HRD-115: LCP and JSON member names are case-sensitive; Go's encoding/json
// matches struct fields case-insensitively, so a wrongly cased member used to
// satisfy required-member checks while also being listed as unknown.
//
// Oracle (independent of the code under test): a member renamed to a different
// case is, by RFC 8259 and LCP section 7.2, an UNKNOWN member. Every leaf value
// of the base document is a unique sentinel, so "the renamed member was used"
// is observable as "its sentinel value appears in the parsed structure".

var dateRE = regexp.MustCompile(`^\d{4}-\d{2}-\d{2}`)

func sentinelBaseLicense(t testing.TB) map[string]any {
	t.Helper()
	doc, _ := buildLicenseTB(t, "pw", nil)
	var m map[string]any
	if err := json.Unmarshal(doc, &m); err != nil {
		t.Fatal(err)
	}
	m["id"] = "sent-id-1"
	m["provider"] = "sent-provider-2"
	m["issued"] = "2031-07-08T01:02:03Z"
	m["updated"] = "2032-09-10T04:05:06Z"
	m["rights"] = map[string]any{"print": 7771, "copy": 7772, "start": "2033-01-02T00:00:00Z", "end": "2034-03-04T00:00:00Z"}
	m["user"] = map[string]any{"id": "sent-uid", "email": "sent-email", "name": "sent-name", "encrypted": []any{"sent-enc"}}
	m["links"] = []any{map[string]any{
		"rel": "sent-rel", "rels": []any{"sent-plural"}, "href": "https://sent.example/href", "type": "sent/type",
		"titles": map[string]any{"en": "sent-title"}, "length": 7773, "hash": "sent-hash", "templated": true,
		"properties": map[string]any{"p": "sent-prop"},
	}}
	enc := m["encryption"].(map[string]any)
	enc["profile"] = "sent-profile"
	ck := enc["content_key"].(map[string]any)
	ck["encrypted_value"], ck["algorithm"] = "sent-ev", "sent-ckalg"
	uk := enc["user_key"].(map[string]any)
	uk["text_hint"], uk["algorithm"], uk["key_check"] = "sent-hint", "sent-ukalg", "sent-kc"
	m["signature"] = map[string]any{"algorithm": "sent-sa", "certificate": "sent-sc", "value": "sent-sv"}
	return m
}

func leafPaths(v any, prefix []string, out *[][]string) {
	switch x := v.(type) {
	case map[string]any:
		for k, c := range x {
			p := append(append([]string{}, prefix...), k)
			*out = append(*out, p)
			leafPaths(c, p, out)
		}
	case []any:
		for i, c := range x {
			leafPaths(c, append(append([]string{}, prefix...), fmt.Sprint(i)), out)
		}
	}
}

func get(v any, path []string) any {
	for _, k := range path {
		switch x := v.(type) {
		case map[string]any:
			v = x[k]
		case []any:
			var i int
			fmt.Sscan(k, &i)
			v = x[i]
		}
	}
	return v
}

// rename returns a deep copy of base with the member at path renamed to rename(last).
func rename(base map[string]any, path []string, to string) map[string]any {
	b, _ := json.Marshal(base)
	var m map[string]any
	_ = json.Unmarshal(b, &m)
	parent := get(m, path[:len(path)-1]).(map[string]any)
	last := path[len(path)-1]
	parent[to] = parent[last]
	delete(parent, last)
	return m
}

func sentinels(v any, out *[]string) {
	switch x := v.(type) {
	case string:
		if strings.HasPrefix(x, "sent-") || strings.HasPrefix(x, "https://sent.example") || x == "sent/type" || dateRE.MatchString(x) && strings.HasPrefix(x[:4], "20") && x[:4] >= "2030" {
			if dateRE.MatchString(x) {
				x = x[:10]
			}
			*out = append(*out, x)
		}
	case float64:
		if x >= 7771 && x <= 7773 {
			*out = append(*out, fmt.Sprint(int(x)))
		}
	case map[string]any:
		for _, c := range x {
			sentinels(c, out)
		}
	case []any:
		for _, c := range x {
			sentinels(c, out)
		}
	}
}

func dump(l *License) string {
	c := *l
	c.Raw = nil
	c.UnknownMembers = nil
	return fmt.Sprintf("%+v", c)
}

// TestHRD115ParseUsesNoCaseVariantMember renames EVERY member at EVERY depth of
// a fully populated license, one at a time, to its upper-case form, and asserts
// Parse either rejects the document or never uses the renamed member's value.
func TestHRD115ParseUsesNoCaseVariantMember(t *testing.T) {
	base := sentinelBaseLicense(t)
	if _, err := Parse(mustJSON(t, base)); err != nil {
		t.Fatalf("base must parse: %v", err)
	}
	var paths [][]string
	leafPaths(base, nil, &paths)
	sort.Slice(paths, func(i, j int) bool { return strings.Join(paths[i], "/") < strings.Join(paths[j], "/") })
	n := 0
	for _, p := range paths {
		last := p[len(p)-1]
		if _, isIndex := fmt.Sscan(last, new(int)); isIndex == nil || strings.ToUpper(last) == last {
			continue
		}
		// members inside free-form maps are data, not LCP member names
		if strings.Contains(strings.Join(p, "/"), "titles/") || strings.Contains(strings.Join(p, "/"), "properties/") {
			continue
		}
		n++
		name := strings.Join(p, "/")
		t.Run(name, func(t *testing.T) {
			v := rename(base, p, strings.ToUpper(last))
			lic, err := Parse(mustJSON(t, v))
			if err != nil {
				return // rejecting is allowed
			}
			var s []string
			sentinels(get(base, p), &s)
			d := dump(lic)
			for _, x := range s {
				if strings.Contains(d, x) {
					t.Errorf("renamed member %q was used: value %q found in parsed license %s", name, x, d)
				}
			}
			if len(p) == 1 && last != "signature" {
				found := false
				for _, u := range lic.UnknownMembers {
					found = found || u == strings.ToUpper(last)
				}
				if !found {
					t.Errorf("top-level %q accepted but not listed unknown: %v", strings.ToUpper(last), lic.UnknownMembers)
				}
			}
		})
	}
	if n < 30 {
		t.Fatalf("enumerated only %d member paths; the walker is broken", n)
	}
}

func TestHRD115RequiredMembersNotSatisfiedByVariant(t *testing.T) {
	base := sentinelBaseLicense(t)
	for _, p := range []string{"id", "provider", "issued", "encryption", "links", "signature",
		"encryption/profile", "encryption/content_key", "encryption/content_key/encrypted_value", "encryption/content_key/algorithm",
		"encryption/user_key", "encryption/user_key/algorithm", "encryption/user_key/key_check", "encryption/user_key/text_hint",
		"links/0/href", "signature/algorithm", "signature/certificate", "signature/value"} {
		path := strings.Split(p, "/")
		for _, variant := range []string{strings.ToUpper(path[len(path)-1]), strings.ToUpper(path[len(path)-1][:1]) + path[len(path)-1][1:]} {
			_, err := Parse(mustJSON(t, rename(base, path, variant)))
			if !errors.Is(err, ErrIncomplete) {
				t.Errorf("%s as %q: want ErrIncomplete, got %v", p, variant, err)
			}
		}
	}
}

func TestHRD115IssueProbe(t *testing.T) { // the probe of the item
	doc, _ := buildLicenseTB(t, "", func(m map[string]any) { m["ID"] = m["id"]; delete(m, "id") })
	l, err := Parse(doc)
	if err == nil || l != nil || !errors.Is(err, ErrIncomplete) || !strings.Contains(err.Error(), "id") {
		t.Fatalf("ID instead of id: want ErrIncomplete naming id, got %v / %v", l, err)
	}
}

func TestHRD115BothCasesExactWins(t *testing.T) {
	for _, order := range []string{`{"id":"exact","ID":"variant"`, `{"ID":"variant","id":"exact"`} {
		doc, _ := buildLicenseTB(t, "pw", nil)
		body := strings.TrimPrefix(strings.TrimSpace(string(doc)), "{")
		body = regexp.MustCompile(`"id":\s*"[^"]*",`).ReplaceAllString(body, "")
		l, err := Parse([]byte(order + "," + body))
		if err != nil {
			t.Fatalf("%s: %v", order, err)
		}
		if l.ID != "exact" || strings.Join(l.UnknownMembers, ",") != "ID" {
			t.Errorf("%s: id=%q unknown=%v, want exact / [ID]", order, l.ID, l.UnknownMembers)
		}
	}
}

func TestHRD115LinkUnmarshalCaseSensitive(t *testing.T) {
	var l Link
	if err := json.Unmarshal([]byte(`{"HREF":"x","Rel":"r","LENGTH":5,"href":"ok"}`), &l); err != nil {
		t.Fatal(err)
	}
	if l.Href != "ok" || l.Rel != "" || l.Length != 0 {
		t.Fatalf("variant members used: %+v", l)
	}
}

func sentinelStatus() map[string]any {
	return map[string]any{
		"id": "sent-lsd-id", "status": "active", "message": "sent-msg",
		"updated":          map[string]any{"license": "2031-01-02T00:00:00Z", "status": "2032-03-04T00:00:00Z"},
		"potential_rights": map[string]any{"end": "2033-05-06T00:00:00Z"},
		"links": []any{
			map[string]any{"rel": "license", "href": "https://sent.example/lic", "type": "sent/type", "title": "sent-title", "profile": "sent-profile", "templated": true},
		},
		"events": []any{map[string]any{"type": "register", "name": "sent-evname", "id": "sent-evid", "timestamp": "2034-07-08T00:00:00Z"}},
	}
}

func TestHRD115StatusDocumentUsesNoCaseVariantMember(t *testing.T) {
	base := sentinelStatus()
	if _, err := ParseStatusDocument(mustJSON(t, base)); err != nil {
		t.Fatal(err)
	}
	var paths [][]string
	leafPaths(base, nil, &paths)
	n := 0
	for _, p := range paths {
		last := p[len(p)-1]
		if _, e := fmt.Sscan(last, new(int)); e == nil {
			continue
		}
		n++
		name := strings.Join(p, "/")
		d, err := ParseStatusDocument(mustJSON(t, rename(base, p, strings.ToUpper(last))))
		if err != nil {
			continue
		}
		var s []string
		sentinels(get(base, p), &s)
		if last == "status" {
			s = []string{"active"}
		}
		got := fmt.Sprintf("%+v", *d)
		for _, x := range s {
			if strings.Contains(got, x) {
				t.Errorf("status member %q renamed but its value %q was used: %s", name, x, got)
			}
		}
	}
	if n < 15 {
		t.Fatalf("only %d paths", n)
	}
}

func TestHRD115StatusRequiredNotSatisfiedByVariant(t *testing.T) {
	for _, p := range []string{"id", "status", "message", "updated", "links", "updated/license", "updated/status", "links/0/href", "links/0/rel"} {
		path := strings.Split(p, "/")
		_, err := ParseStatusDocument(mustJSON(t, rename(sentinelStatus(), path, strings.ToUpper(path[len(path)-1]))))
		if !errors.Is(err, ErrStatusDocument) {
			t.Errorf("%s upper-cased: want ErrStatusDocument, got %v", p, err)
		}
	}
}

func TestHRD115ProblemDocumentCaseSensitive(t *testing.T) {
	p := newLSDProblem(400, []byte(`{"TYPE":"sent-t","Title":"sent-ti","DETAIL":"sent-d"}`))
	if p.IsProblemDocument() || p.Type != "" || p.Title != "" || p.Detail != "" {
		t.Fatalf("variant problem members used: %+v", p)
	}
	p = newLSDProblem(400, []byte(`{"type":"t","title":"ti","Detail":"d"}`))
	if !p.IsProblemDocument() || p.Detail != "" || p.Title != "ti" {
		t.Fatalf("exact members must be used and variant ignored: %+v", p)
	}
}

func mustJSON(t testing.TB, v any) []byte {
	t.Helper()
	b, err := json.Marshal(v)
	if err != nil {
		t.Fatal(err)
	}
	return b
}

type hrd115Inner struct {
	Deep string `json:"deep_name"`
}
type hrd115Outer struct {
	hrd115Inner
	Plain string `json:"plain"`
	Skip  string `json:"-"`
	Untag string
	List  []hrd115Inner  `json:"list"`
	Free  map[string]any `json:"free"`
}

// exactMembers unit table: embedded (promoted) fields, untagged names, json:"-",
// slices of structs, free-form maps (member names are data there), non-objects.
func TestHRD115ExactMembersTable(t *testing.T) {
	cases := []struct{ in, want string }{
		{`{"DEEP_NAME":"v","deep_name":"w"}`, `{"deep_name":"w","\u0000DEEP_NAME":"v"}`},
		{`{"DEEP_NAME":"v"}`, `{"\u0000DEEP_NAME":"v"}`},
		{`{"PLAIN":1,"Untag":2,"UNTAG":3,"skip":4}`, `{"Untag":2,"\u0000PLAIN":1,"\u0000UNTAG":3,"skip":4}`},
		{`{"list":[{"Deep_Name":1},{"deep_name":2}]}`, `{"list":[{"\u0000Deep_Name":1},{"deep_name":2}]}`},
		{`{"free":{"ABC":1,"abc":2}}`, ``}, // unchanged: bytes returned as received
		{`{"exact":1}`, ``},
		{`[1,2]`, ``}, {`"x"`, ``}, {`{"a":`, ``}, {`{"plain":"x"} {}`, ``},
	}
	for _, c := range cases {
		got := string(exactMembers([]byte(c.in), reflect.TypeOf(hrd115Outer{})))
		// the marker byte is an implementation detail: any control byte prefix is equivalent
		got = regexp.MustCompile(`\\u000[0-9a-f]`).ReplaceAllString(got, `\u0000`)
		want := c.want
		if want == "" {
			want = c.in
		}
		if want != c.want && want == c.in {
			// unchanged expected
		} else {
			var a, b any
			if json.Unmarshal([]byte(got), &a) != nil || json.Unmarshal([]byte(want), &b) != nil || !reflect.DeepEqual(a, b) {
				t.Errorf("exactMembers(%s) = %s, want %s", c.in, got, want)
			}
			continue
		}
		if got != want {
			t.Errorf("exactMembers(%s) = %s, want it unchanged", c.in, got)
		}
	}
}

// BenchmarkHRD115Parse measures Parse and ParseStatusDocument, the cost the
// exact-members pre-pass adds to every license and status document.
func BenchmarkHRD115Parse(b *testing.B) {
	lic := mustJSON(b, sentinelBaseLicense(b))
	st := mustJSON(b, sentinelStatus())
	b.Run("License", func(b *testing.B) {
		b.ReportAllocs()
		for i := 0; i < b.N; i++ {
			if _, err := Parse(lic); err != nil {
				b.Fatal(err)
			}
		}
	})
	b.Run("Status", func(b *testing.B) {
		b.ReportAllocs()
		for i := 0; i < b.N; i++ {
			if _, err := ParseStatusDocument(st); err != nil {
				b.Fatal(err)
			}
		}
	})
}
