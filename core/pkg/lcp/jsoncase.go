package lcp

import (
	"bytes"
	"encoding/json"
	"reflect"
	"strings"
)

// encoding/json matches an object member to a struct field case-insensitively
// ("ID" fills a field tagged "id"). LCP and JSON member names are
// case-sensitive, so a wrongly cased member is an UNKNOWN member (LCP §7.2:
// ignored), never a stand-in for a required one (HRD-115).
//
// exactMembers is the one place that repairs this for every typed decode of an
// external document in this package. It returns a copy of doc in which, at
// every depth the target type describes, a member whose name equals a field name
// only ignoring case (and not exactly) is renamed so that no field matches it.
// The renamed member then decodes as an unknown member, so the typed decode sees
// exactly the members that are spelled exactly. doc itself is never modified,
// and a document that cannot be decoded is returned unchanged so the typed
// decode reports the syntax error in its own words.
func exactMembers(doc []byte, typ reflect.Type) []byte {
	var v any
	dec := json.NewDecoder(bytes.NewReader(doc))
	dec.UseNumber()
	if err := dec.Decode(&v); err != nil {
		return doc
	}
	if _, err := dec.Token(); err == nil || err.Error() != "EOF" {
		return doc // trailing data: let the caller's decode report it
	}
	if !fixValue(v, typ) {
		return doc // nothing was renamed: keep the received bytes
	}
	out, err := json.Marshal(v)
	if err != nil {
		return doc
	}
	return out
}

// fixValue walks v alongside typ and reports whether it renamed any member.
func fixValue(v any, typ reflect.Type) bool {
	for typ.Kind() == reflect.Pointer {
		typ = typ.Elem()
	}
	switch x := v.(type) {
	case []any:
		if typ.Kind() != reflect.Slice && typ.Kind() != reflect.Array {
			return false
		}
		changed := false
		for _, e := range x {
			changed = fixValue(e, typ.Elem()) || changed
		}
		return changed
	case map[string]any:
		if typ.Kind() != reflect.Struct {
			return false // free-form map or interface: member names are data
		}
		fields := jsonFields(typ)
		changed := false
		for k, val := range x {
			if ft, exact := fields[k]; exact {
				changed = fixValue(val, ft) || changed
				continue
			}
			for name := range fields {
				if strings.EqualFold(name, k) {
					// "\x00" cannot start a field name, so the member is unknown.
					delete(x, k)
					x["\x00"+k] = val
					changed = true
					break
				}
			}
		}
		return changed
	}
	return false
}

// jsonFields maps each exact JSON member name of a struct to its field type.
// Embedded structs without a tag contribute their fields, as encoding/json does.
func jsonFields(typ reflect.Type) map[string]reflect.Type {
	out := map[string]reflect.Type{}
	for i := 0; i < typ.NumField(); i++ {
		f := typ.Field(i)
		tag := f.Tag.Get("json")
		if tag == "-" {
			continue
		}
		name, _, _ := strings.Cut(tag, ",")
		if f.Anonymous && name == "" {
			ft := f.Type
			for ft.Kind() == reflect.Pointer {
				ft = ft.Elem()
			}
			if ft.Kind() == reflect.Struct {
				for k, t := range jsonFields(ft) {
					out[k] = t
				}
				continue
			}
		}
		if !f.IsExported() {
			continue
		}
		if name == "" {
			name = f.Name
		}
		out[name] = f.Type
	}
	return out
}
