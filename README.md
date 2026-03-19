# High School Institution Identity and Change Over Time

## Overview

This solution addresses the challenge of maintaining reliable high school institution records across time, handling name changes, merges, closures, and noisy partner data.

## Repository Structure

```
├── docs/
│   ├── approach.md          # Design approach, tradeoffs, and matching strategy
│   └── governance.md        # Process and governance recommendations
├── diagrams/
│   ├── er_diagram.md        # Entity-Relationship diagram (Mermaid)
│   └── data_flow.md         # Data flow diagrams (Mermaid)
├── sql/
│   └── schema.sql           # Complete DDL for the data model
├── matching/
│   ├── matcher.py           # Fuzzy matching and resolution engine
│   └── test_matcher.py      # Tests for the matching logic
└── README.md
```

## Quick Start

### View Diagrams

The diagrams use [Mermaid](https://mermaid.js.org/) syntax and render natively on GitHub.

### Run the Matching Code

```bash
cd matching
pip install thefuzz python-Levenshtein
python matcher.py
python test_matcher.py
```

## Key Design Decisions

1. **Temporal institution model**: Institutions have a permanent identity (`institution`) with time-varying attributes tracked in `institution_version`. This lets us answer "what was this school called in 2011?"

2. **Lifecycle events as first-class entities**: Renames, merges, and closures are stored in `institution_event` with typed relationships, enabling full lineage traversal.

3. **Partner crosswalks with confidence**: Each partner mapping includes a confidence score, match method, and review status — supporting both automated and human-in-the-loop workflows.

4. **Matching pipeline**: Normalize → candidate retrieval (trigram/phonetic) → pairwise scoring → confidence threshold → human review queue.

## Author

Ali — Sr. Software Engineer / Data Engineer candidate
