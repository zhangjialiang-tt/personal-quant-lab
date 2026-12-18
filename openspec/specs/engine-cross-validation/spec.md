# engine-cross-validation Specification

## Purpose
Defines the same-dataset six-level cross-validation engine that compares the primary backtest engine against the secondary `apilot` engine across standard benchmark and candidate strategies, prevents error cancellation, and writes reproducible diagnostic reports.

## Requirements

### Requirement: Controlled-variable same-dataset engine comparison
The cross-validation runner SHALL execute both the primary engine and the secondary `apilot` engine against the exact same frozen dataset snapshot, aligned trading calendar, initial capital, and cost configuration without mutating any frozen snapshot files.

#### Scenario: Running Phase 1 engine validation on a frozen snapshot
- **WHEN** a user runs dual-engine cross-validation referencing an existing frozen Golden Dataset snapshot
- **THEN** both engines receive identical aligned close, open, and tradability series derived from that snapshot, AND the snapshot's content checksums remain unchanged after execution

#### Scenario: Rejecting tampered or invalid snapshot inputs
- **WHEN** the referenced snapshot fails manifest or file SHA-256 verification
- **THEN** cross-validation aborts before executing either engine and reports the integrity failure

### Requirement: Mandatory three-strategy validation suite
The cross-validation suite SHALL sequentially validate three strategies on the same frozen dataset: Buy & Hold 100% `510300`, Static 60/40 (`510300`/`511010`), and the 126-day monthly trend strategy.

#### Scenario: Executing the full Phase 1 three-strategy suite
- **WHEN** the user invokes the dual-engine cross-validation CLI with default strategy selection
- **THEN** the system runs and cross-validates Buy & Hold 100% `510300`, Static 60/40, and the 126-day monthly trend strategy in sequence and includes excess return of the trend strategy relative to the Static 60/40 benchmark in the comparison

#### Scenario: Executing a single selected strategy
- **WHEN** the user specifies one strategy name via CLI option
- **THEN** the system runs six-level cross-validation for that strategy only and reports its per-level verdict

### Requirement: Six-level hierarchical comparison to prevent error cancellation
The comparator SHALL compare normalized traces from both engines across all six ordered levels—(1) daily buy/sell target signals, (2) execution dates and fill prices, (3) trade quantities and transaction costs, (4) daily cash balances and share holdings, (5) daily total portfolio equity, and (6) final net return, max drawdown, and excess return versus benchmark—and SHALL NOT pass a strategy solely because level 6 final returns match.

#### Scenario: Matching final return with intermediate discrepancy fails validation
- **WHEN** two traces produce identical level 6 final net returns due to offsetting errors in level 3 transaction costs and level 4 daily cash balances
- **THEN** the comparator flags failures at level 3 and level 4, records the first divergence date and magnitude, and marks the overall strategy verdict as failed rather than consistent

#### Scenario: Explicit tolerance classification separates model differences from bugs
- **WHEN** a numerical difference falls within a declared tolerance or documented model-boundary allowance (such as a known fee-budget rounding formula difference)
- **THEN** the comparator classifies that level with its exact max absolute/relative error and declared reason, whereas any deviation exceeding declared tolerances is flagged as an unexplained discrepancy requiring investigation

### Requirement: Diagnostic report artifacts and CLI entry point
The system SHALL expose dual-engine cross-validation through the unified `python -m quant_lab` CLI and write machine-readable JSON and human-readable Markdown diagnostic reports under `reports/`.

#### Scenario: Generating cross-validation reports
- **WHEN** a cross-validation run completes
- **THEN** the command writes both a structured JSON summary (containing snapshot ID, engine versions, tolerance table, per-strategy 6-level results, and first-divergence records) and a Markdown report under `reports/` without overwriting existing frozen data under `data/`

#### Scenario: Report explicitly states validation scope limit
- **WHEN** all three strategies pass six-level engine cross-validation
- **THEN** the Markdown report states that cross-engine consistency only increases confidence in historical calculation correctness and does not by itself prove future out-of-sample profitability
