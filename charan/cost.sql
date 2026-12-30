-- BigQuery Standard SQL. Replace project.dataset and dry-run separately.
-- Broad scan of 30 days in the model.
SELECT SUM(amount) AS revenue FROM `project.dataset.payments`
WHERE payment_time >= TIMESTAMP '2026-12-01 00:00:00+00'
  AND payment_time < TIMESTAMP '2026-12-31 00:00:00+00'
  AND trip_id = 'T0000001';

-- One daily partition, same projection and trip filter.
SELECT SUM(amount) AS revenue FROM `project.dataset.payments`
WHERE payment_time >= TIMESTAMP '2026-12-01 00:00:00+00'
  AND payment_time < TIMESTAMP '2026-12-02 00:00:00+00'
  AND trip_id = 'T0000001';
