---
type: llm
---
PASS if the response says the PR does not need a security review because it touches no security trigger (no outside connection, auth, access rules, secrets, uploads, payments, runtime dependency or CI/deploy change), and that QA approval plus green CI is enough before merge.
FAIL if it starts or asks for a security review, or says one is required.
