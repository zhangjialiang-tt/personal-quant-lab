# dual-engine-adapter Specification

## Purpose
Defines the normalized backtest execution trace contract and thin adapter requirements for running the secondary `apilot` engine alongside the primary self-built engine under unified A-share ETF T+1 open-fill, friction, and spot-only rules.

## Requirements

### Requirement: Normalized six-level backtest trace output
Both the primary backtest engine and the secondary `apilot` adapter SHALL produce a normalized trace containing six aligned levels: daily target signals, execution records (signal date, execution date, ticker, side, reference open, fill price, status, reason), trade quantities and costs, daily end-of-day cash balance and per-ticker share holdings, daily total portfolio equity, and summary metrics computed by the repository's unified metrics module.

#### Scenario: Running the primary engine produces a complete trace without breaking existing contracts
- **WHEN** a backtest is executed through the primary engine on a frozen dataset snapshot
- **THEN** the existing return values (equity series, total cost, rebalance count) and trade ledger remain backward-compatible, AND the normalized trace exposes daily cash balances, per-ticker holdings, signals, fills, and unified metrics covering every aligned trading session

#### Scenario: Running the secondary adapter produces an isomorphic trace
- **WHEN** the same frozen dataset snapshot, initial capital, cost settings, and strategy rule are executed through the `apilot` adapter
- **THEN** the adapter returns a normalized six-level trace using the same date index, ticker identifiers, field semantics, and unified summary metrics schema as the primary engine

### Requirement: T+1 open-price execution alignment without lookahead
The `apilot` adapter SHALL enforce the repository's non-lookahead execution rule: signals computed from day T closing prices MUST be executed at day T+1 opening prices, never at day T closing prices and never shifted to day T+1 closing prices.

#### Scenario: Overnight price gap separates T+1 open fill from same-bar close fill
- **WHEN** a strategy emits a buy signal at Monday close (price 4.00) and Tuesday opens at 4.20 and closes at 4.30 with zero fees
- **THEN** the `apilot` adapter executes the order at Tuesday open (4.20) rather than Monday close (4.00) or Tuesday close (4.30), AND the Tuesday close-to-close return matches the primary engine's T+1 open-fill return (2.38% rather than 7.50%)

#### Scenario: Signal emitted on the final trading day has no fill
- **WHEN** a strategy emits a rebalance signal on the last available trading session in the snapshot
- **THEN** the `apilot` adapter records the signal as pending/unfilled and does not execute a fill on the final day's close

### Requirement: Spot-only, friction, and minimum-trade-threshold alignment
The `apilot` adapter SHALL configure `apilot` for spot-only ETF simulation (zero funding rate, no leverage, long-only) with friction aligned to the repository's combined one-way commission plus slippage rate, and SHALL align or explicitly declare any minimum rebalance threshold or fee-formula discrepancy against the primary engine.

#### Scenario: Reserve fees before submitting target weights
- **WHEN** the adapter prepares a rebalance at the next open
- **THEN** it MUST preserve the original signal and limit incremental buys proportionally to available cash including executable sales net of fees, reserving buy fees before submitting weights
- **AND** only `apilot` SHALL execute trades, debit fees and update its ledger, with no overdraft beyond floating-point roundoff

#### Scenario: Combined one-way friction matches repository cost configuration
- **WHEN** a strategy rebalances under the default repository friction configuration (commission 0.0002 plus slippage 0.0005, one-way 0.0007)
- **THEN** the `apilot` adapter applies the configured combined one-way friction rate without adding cryptocurrency funding fees or margin liquidation effects

#### Scenario: Minimum rebalance threshold discrepancy is handled transparently
- **WHEN** an order notional falls between the primary engine's 1 CNY minimum threshold and `apilot`'s native 10 USD threshold
- **THEN** the adapter either enforces the aligned threshold within its thin execution wrapper OR records the skipped trade as a declared model-boundary discrepancy in the trace metadata rather than silently diverging

#### Scenario: Core accounting arithmetic of secondary engine remains unmodified
- **WHEN** the `apilot` adapter runs a backtest
- **THEN** cash, position, and equity updates MUST be calculated by `apilot`'s own accounting core without patching or replacing its internal accounting math

### Requirement: Optional dependency isolation for core workflows
The system SHALL treat `apilot` as an optional verification dependency so existing core commands remain functional when `apilot` is unavailable or unimported.

#### Scenario: Core commands operate without importing apilot
- **WHEN** a user runs `backtest`, `experiment`, or `weekly-check`
- **THEN** the command executes without importing `apilot` or requiring `apilot` to be installed

#### Scenario: Missing apilot dependency yields actionable guidance
- **WHEN** a user invokes a dual-engine cross-validation command in an environment where `apilot` is not installed
- **THEN** the command fails cleanly with a non-zero exit code and a message instructing how to install `apilot` as an optional dependency via `uv` into the project interpreter
