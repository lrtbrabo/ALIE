# LSDP Data Quality (Expectations)

## Overview

Expectations = data quality constraints applied to each record during processing.

**Requirements:**
- Advanced edition required
- Only streaming tables and materialized views support expectations

## Expectation Components

1. **Name**: Unique identifier per dataset (e.g., `valid_customer_id`)
2. **Constraint**: SQL boolean expression (e.g., `customer_id IS NOT NULL`)
3. **Action**: What to do on violation

## Actions

| Action | Behavior | Metrics Recorded |
|--------|----------|------------------|
| warn (default) | Keep invalid rows, log | Yes |
| drop | Remove invalid rows before write | Yes |
| fail | Stop pipeline immediately | No (fails before recording) |

## Python Syntax

### Single Expectation

```python
@dp.expect("name", "sql_condition")           # warn
@dp.expect_or_drop("name", "sql_condition")   # drop
@dp.expect_or_fail("name", "sql_condition")   # fail
```

**Example:**
```python
@dp.table()
@dp.expect_or_drop("valid_id", "order_id IS NOT NULL")
@dp.expect("positive_amount", "amount > 0")
def validated_orders():
    return spark.readStream.table("raw_orders")
```

### Multiple Expectations

```python
validations = {
    "valid_id": "order_id IS NOT NULL",
    "valid_customer": "customer_id IS NOT NULL",
    "positive_amount": "amount > 0",
    "valid_date": "order_date <= current_date()"
}

@dp.expect_all(validations)           # warn all
@dp.expect_all_or_drop(validations)   # drop if ANY fail
@dp.expect_all_or_fail(validations)   # fail if ANY fail
```

### On create_streaming_table()

```python
dp.create_streaming_table(
    name="validated_events",
    expect_all={"not_null": "id IS NOT NULL"},
    expect_all_or_drop={"valid_type": "event_type IN ('A','B','C')"},
    expect_all_or_fail={"critical": "timestamp IS NOT NULL"}
)

@dp.append_flow(target="validated_events")
def events_flow():
    return spark.readStream.table("raw_events")
```

## SQL Syntax

```sql
CREATE OR REFRESH STREAMING TABLE validated_orders (
  CONSTRAINT valid_id EXPECT (order_id IS NOT NULL),
  CONSTRAINT positive_amount EXPECT (amount > 0) ON VIOLATION DROP ROW,
  CONSTRAINT valid_customer EXPECT (customer_id IS NOT NULL) ON VIOLATION FAIL UPDATE
)
AS SELECT * FROM STREAM(raw_orders)
```

## Constraint Expression Rules

**Allowed:**
- Standard SQL conditions: `=`, `!=`, `>`, `<`, `>=`, `<=`
- `IS NULL`, `IS NOT NULL`
- `IN (...)`, `BETWEEN`
- `AND`, `OR`, `NOT`
- SQL functions: `length()`, `upper()`, `current_date()`, etc.
- Column references

**NOT Allowed:**
- Custom Python functions
- External service calls
- Subqueries referencing other tables

## Example Constraints

```sql
-- Simple null check
CONSTRAINT not_null EXPECT (id IS NOT NULL)

-- Range validation
CONSTRAINT valid_age EXPECT (age BETWEEN 0 AND 120)

-- String validation
CONSTRAINT valid_email EXPECT (email LIKE '%@%.%')

-- Date validation
CONSTRAINT not_future EXPECT (created_at <= current_timestamp())

-- Conditional validation
CONSTRAINT valid_status EXPECT (
  (status = 'ACTIVE' AND balance >= 0) OR
  (status = 'CLOSED' AND close_date IS NOT NULL)
)

-- Multiple columns
CONSTRAINT dates_ordered EXPECT (start_date <= end_date)
```

## Viewing Metrics

### UI
Jobs & Pipelines → Select Pipeline → Dataset → Data Quality tab

### Event Log Query

```sql
SELECT
  timestamp,
  details:flow_progress:data_quality:expectations
FROM event_log('<pipeline_id>')
WHERE event_type = 'flow_progress'
```

### Metrics Available

- `passed_records`: Records meeting constraint
- `failed_records`: Records violating constraint
- `dropped_records`: Records removed (drop action)

## Best Practices

1. **Name meaningfully**: `valid_customer_id` not `check1`

2. **Fail fast for critical**: Use `expect_or_fail` for data that must be valid

3. **Drop bad data early**: Use `expect_or_drop` in bronze/silver layers

4. **Warn for monitoring**: Use `expect` (warn) for non-critical metrics

5. **Combine strategically:**
```python
@dp.table()
@dp.expect_or_fail("critical_id", "id IS NOT NULL")      # Stop if missing
@dp.expect_or_drop("valid_format", "format = 'valid'")   # Drop bad format
@dp.expect("completeness", "optional_field IS NOT NULL") # Monitor only
def layered_validation():
    return ...
```

## Limitations

- Cannot use expectations on views (only streaming tables and MVs)
- `fail` action prevents metric recording (pipeline stops first)
- Expectations defined on `create_streaming_table()` apply to all flows targeting that table
- Cannot define expectations directly in `@dp.append_flow()` - must be on target table

## Quarantine Pattern

For capturing invalid records:

```python
# Main table with validation
@dp.table()
@dp.expect_or_drop("valid", "amount > 0")
def valid_orders():
    return spark.readStream.table("raw_orders")

# Quarantine table for invalid
@dp.table()
def quarantine_orders():
    return spark.readStream.table("raw_orders").filter("amount <= 0")
```
