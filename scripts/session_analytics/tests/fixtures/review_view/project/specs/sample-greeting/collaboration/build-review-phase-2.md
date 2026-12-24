---
feature_id: sample-greeting
phase: build
verdict: FAIL
rounds_completed: 2
bypass: true
---

# Peer Review: sample-greeting — phase 2

**Reviewer**: deepseek
**Verdict**: bypassed by a person (/review-decide approve, escalation esc-1)

- [blocking] f-8e17c0b9: the French greeting drops the name when it has an accent (src/greeting.py)
- [warning] f-1c62fa05: no test covers a name with an accent (tests/test_greeting.py)
