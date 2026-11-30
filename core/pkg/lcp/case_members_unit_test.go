package lcp

import (
	"encoding/json"
	"reflect"
	"regexp"
	"testing"
)

type hrd115Inner struct {
	Deep string `json:"deep_name"`
}
type HRD115Emb struct {
	X string `json:"x_name"`
}
type HRD115Emb2 struct {
	Y string `json:"y_name"`
}

type hrd115Outer struct {
	HRD115Emb2 `json:"emb2"`
	List2      []hrd115Inner `json:"list2"`

	hrd115Inner
	*HRD115Emb
	Tagged HRD115Emb `json:"tagged"`
	hidden string
	Plain  string `json:"plain"`
	Skip   string `json:"-"`
	Untag  string
	List   []hrd115Inner  `json:"list"`
	Free   map[string]any `json:"free"`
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
		{`{"X_NAME":1}`, `{"\u0000X_NAME":1}`}, // embedded POINTER struct is flattened (R12)
		{`{"tagged":{"X_NAME":1}}`, `{"tagged":{"\u0000X_NAME":1}}`},
		{`{"TAGGED":{"x_name":1},"x_name":2}`, `{"\u0000TAGGED":{"x_name":1},"x_name":2}`}, // tagged embedded is NOT flattened
		{`{"EMB2":{"y_name":1}}`, `{"\u0000EMB2":{"y_name":1}}`},                           // tagged embedded struct is a normal member (N9)
		{`{"Y_NAME":1}`, ``}, // ...and its fields are not promoted
		{`{"list":[{"Deep_Name":1}],"list2":[{"Deep_Name":2}]}`, `{"list":[{"\u0000Deep_Name":1}],"list2":[{"\u0000Deep_Name":2}]}`}, // every sibling is walked (N8)
		{`{"HIDDEN":1}`, ``}, // unexported: never a member
		{`{"list":[{"Deep_Name":1},{"DEEP_NAME":2}]}`, `{"list":[{"\u0000Deep_Name":1},{"\u0000DEEP_NAME":2}]}`},
		{`{"PLAIN":1,"UNTAG":2}`, `{"\u0000PLAIN":1,"\u0000UNTAG":2}`},
		{`{"\u017fkip":1,"skip":2}`, ``},                                              // json:"-" field: nothing to rename to
		{"{ \"plain\" : \"\\u0041\" ,\n \"zzz\":1.50 , \"a\":9007199254740993 }", ``}, // non-canonical bytes, nothing renamed: returned as received (R7)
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
