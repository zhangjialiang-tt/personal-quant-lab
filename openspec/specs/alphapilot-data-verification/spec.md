# alphapilot-data-verification Specification

## Purpose
Defines the Phase 2 admission gate, backward-adjustment synthesis, frozen snapshot packaging, and A/B/C/D four-cell controlled-variable matrix verification for evaluating AlphaPilot as a secondary A-share ETF data source alongside AkShare.

## Requirements

### Requirement: Three-point admission gate for AlphaPilot A-share data
Before running dual-source backtests, the system SHALL evaluate and record three mandatory admission checks for AlphaPilot data: (1) coverage of exchange-traded ETFs `510300` and `511010` over the target date window, (2) availability of complete historical dividend and split events required to reconstruct backward-adjusted (`hfq`) prices, and (3) documented assessment of upstream independence from Eastmoney/AkShare alongside inspection of AlphaPilot `DATA_CHANGELOG.md` correction dates.

#### Scenario: Missing target ETF coverage blocks Phase 2 matrix execution
- **WHEN** the admission check finds that AlphaPilot A-share data does not cover `510300` or `511010`
- **THEN** the gate outputs a `blocked` / `insufficient_evidence` admission report detailing the missing symbols and does not fabricate or substitute AkShare series to force a four-cell matrix pass

#### Scenario: Missing AlphaPilot credentials fails gracefully without bypassing access controls
- **WHEN** AlphaPilot data files are unavailable locally and official plugin authentication has not been completed by the user
- **THEN** the command stops cleanly, records the missing official data acquisition prerequisite in the gate report, and does not attempt to bypass authentication or probe undocumented storage endpoints

#### Scenario: Incomplete dividend or split history blocks adjusted-price parity
- **WHEN** AlphaPilot provides unadjusted OHLCV bars for `510300` or `511010` without complete dividend/split corporate action events
- **THEN** the gate flags adjustment-parity failure and blocks automated C/D matrix execution until corporate-action coverage is confirmed

### Requirement: Backward-adjusted snapshot synthesis and isolation
When AlphaPilot data passes the admission gate, the system SHALL synthesize backward-adjusted (`hfq`) OHLCV frames from unadjusted bars plus dividend/split events and freeze them as an immutable content-addressed snapshot isolated from existing AkShare Golden Dataset snapshots.

#### Scenario: Freezing an AlphaPilot snapshot preserves existing Golden Datasets
- **WHEN** AlphaPilot raw bars and corporate-action events are converted and frozen into a snapshot
- **THEN** the snapshot manifest records `provider`, `adjust` (`hfq-synthesized`), corporate-action provenance, date ranges, and SHA-256 digests, AND no existing AkShare snapshot or CSV cache under `data/` is modified or overwritten

#### Scenario: Re-reading a tampered AlphaPilot snapshot raises an integrity error
- **WHEN** any CSV file or manifest field in a frozen AlphaPilot snapshot is altered
- **THEN** loading that snapshot fails checksum validation before any backtest or cross-source comparison executes

### Requirement: Same-engine dual-source comparison and ttskill auxiliary boundary
The system SHALL compare AkShare and AlphaPilot frozen snapshots using the same backtest engine and identical strategy configuration, and SHALL keep any `ttskill` net-asset-value or dividend event cross-check strictly classified as auxiliary verification rather than independent exchange-price validation.

#### Scenario: Controlling the engine isolates data-source differences
- **WHEN** the AkShare snapshot and AlphaPilot snapshot are both run through the primary engine (Experiment A vs Experiment C)
- **THEN** the comparator reports calendar alignment differences, OHLCV price discrepancies, and six-level backtest differences attributable to market data rather than engine logic

#### Scenario: Auxiliary ttskill NAV checks are not promoted to independent price proof
- **WHEN** `ttskill` fund NAV or dividend event records are included in a data-verification report
- **THEN** the report labels `ttskill` as auxiliary verification and notes ETF market-price premium/discount and unproven upstream independence from Eastmoney

### Requirement: A/B/C/D four-cell controlled-variable verification matrix
When both Phase 1 (dual-engine) and Phase 2 (AlphaPilot data admission) are satisfied, the system SHALL orchestrate the four-cell matrix—A (AkShare + Primary), B (AkShare + `apilot`), C (AlphaPilot + Primary), and D (AlphaPilot + `apilot`)—and evaluate all four directional comparisons: A vs B (engine check), A vs C (data check), B vs D (secondary data confirmation), and C vs D (secondary engine confirmation).

#### Scenario: Full four-cell matrix produces four-way attribution report
- **WHEN** valid AkShare and AlphaPilot snapshots and the `apilot` dependency are all available and the user runs the matrix command
- **THEN** the system executes cells A, B, C, and D across the selected strategies, runs six-level comparisons for A-B, A-C, B-D, and C-D, and writes a unified attribution report under `reports/` distinguishing engine discrepancies from data discrepancies

#### Scenario: Partial availability degrades cleanly to Phase 1 A/B verification
- **WHEN** the user runs matrix verification while AlphaPilot data has not passed admission or is not provided
- **THEN** the system records Phase 2 status as `not_admitted` or `pending_data`, executes only cells A and B (A-B engine comparison), and clearly marks C, D, A-C, B-D, and C-D as skipped rather than passed
