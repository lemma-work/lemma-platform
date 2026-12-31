---
area: Needs you
matters: critical
on: [web]
runs-when: [lemma-frontend/src/outcomes/needs.tsx, lemma-frontend/src/outcomes/answer.tsx, lemma-backend/app/modules/workflow/**]
from: PS-FLOW-012 in docs/product/journeys/automating-work.md
---
# What waits on you is under Needs you, and your answer moves it on

A workflow in Maya's Lemma asks her for one thing, the amount to refund, and then ends. A run of it has started and is waiting for her.

1. Open Needs you.
2. Fill in 40 and send it.

**It holds when** the question is listed before she answers, it leaves Needs you after, and the run finishes with 40 as her answer.
