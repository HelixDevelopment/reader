package lcpfuzz

import (
	"errors"
	"strings"
	"testing"

	"github.com/helixreader/helix/core/pkg/lcp"
)

// TestHRD070ParseCaseVariantEncryptionMember: a top-level "Encryption" member is
// an UNKNOWN member (member names are case-sensitive, HRD-115), so the required
// encryption object is absent and the document is incomplete. Before HRD-115
// encoding/json matched it case-insensitively and Parse reported ErrLicenseSyntax
// from the raw lookup (the pinned behaviour of mutant X18); that was the symptom
// of the production defect HRD-115, now fixed.
// Mutant X18 (hint decode error ignored) is therefore EQUIVALENT again: encryption is
// absent, so Parse returns ErrIncomplete before the hint decode (see hrd070-r6 equiv.tsv;
// the older rulemap entry KILL:X18 via this test is no longer current).
// Oracle: LCP section 7.2 and RFC 8259 (names are case-sensitive; unknown members
// are ignored), applied by hand; not produced by the code under test.
func TestHRD070ParseCaseVariantEncryptionMember(t *testing.T) {
	doc := `{"id":"u","provider":"p","issued":"2020-01-01T00:00:00Z","Encryption":{"profile":"http://readium.org/lcp/basic-profile","content_key":{"encrypted_value":"AA==","algorithm":"http://www.w3.org/2001/04/xmlenc#aes256-cbc"},"user_key":{"text_hint":"h","algorithm":"http://www.w3.org/2001/04/xmlenc#sha256","key_check":"AA=="}},"links":[{"rel":"hint","href":"https://p.example/h"}],"signature":{"algorithm":"a","certificate":"c","value":"v"}}`
	_, err := lcp.Parse([]byte(doc))
	if !errors.Is(err, lcp.ErrIncomplete) || errors.Is(err, lcp.ErrLicenseSyntax) {
		t.Fatalf("case-variant Encryption member: want ErrIncomplete, got %v", err)
	}
	if !strings.Contains(err.Error(), "encryption/profile") {
		t.Fatalf("message should name the missing encryption member: %v", err)
	}
}
