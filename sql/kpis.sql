-- SQLite dialect. For PostgreSQL: strftime('%Y-%m', x) -> to_char(x::timestamp,'YYYY-MM'); julianday diff -> date subtraction.

-- name: monthly_revenue
WITH m AS (
  SELECT strftime('%Y-%m', o.order_purchase_timestamp) AS month,
         ROUND(SUM(oi.price), 2) AS revenue, COUNT(DISTINCT o.order_id) AS orders
  FROM orders o JOIN order_items oi USING (order_id)
  WHERE o.order_status = 'delivered' GROUP BY 1)
SELECT month, revenue, orders,
       ROUND(100.0 * (revenue - LAG(revenue) OVER (ORDER BY month)) / LAG(revenue) OVER (ORDER BY month), 1) AS mom_pct
FROM m ORDER BY month;

-- name: top_categories
SELECT p.product_category_name AS category, ROUND(SUM(oi.price), 0) AS revenue, COUNT(*) AS items
FROM orders o JOIN order_items oi USING (order_id) JOIN products p USING (product_id)
WHERE o.order_status = 'delivered' GROUP BY 1 ORDER BY revenue DESC;

-- name: category_monthly
SELECT strftime('%Y-%m', o.order_purchase_timestamp) AS month, p.product_category_name AS category, ROUND(SUM(oi.price), 0) AS revenue
FROM orders o JOIN order_items oi USING (order_id) JOIN products p USING (product_id)
WHERE o.order_status = 'delivered' GROUP BY 1, 2 ORDER BY 1, 2;

-- name: repeat_customers
WITH c AS (
  SELECT cu.customer_unique_id, COUNT(DISTINCT o.order_id) AS n
  FROM orders o JOIN customers cu USING (customer_id) WHERE o.order_status = 'delivered' GROUP BY 1)
SELECT CASE WHEN n = 1 THEN 'one-time' ELSE 'repeat' END AS segment, COUNT(*) AS customers,
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1) AS pct
FROM c GROUP BY 1;

-- name: delay_vs_review
SELECT CASE WHEN d <= 0 THEN 'on time' WHEN d <= 3 THEN '1-3 days late' WHEN d <= 7 THEN '4-7 days late' ELSE '8+ days late' END AS bucket,
       COUNT(*) AS orders, ROUND(AVG(review_score), 2) AS avg_review
FROM (SELECT r.review_score, CAST(julianday(o.order_delivered_customer_date) - julianday(o.order_estimated_delivery_date) AS INT) AS d
      FROM orders o JOIN reviews r USING (order_id) WHERE o.order_status = 'delivered')
GROUP BY 1 ORDER BY avg_review DESC;

-- name: campaign_roi
SELECT c.channel, ROUND(SUM(c.spend), 0) AS spend, ROUND(SUM(rv.revenue), 0) AS revenue,
       ROUND(100.0 * (SUM(rv.revenue) - SUM(c.spend)) / SUM(c.spend), 1) AS roi_pct
FROM campaigns c
JOIN (SELECT o.campaign_id, SUM(oi.price) AS revenue FROM orders o JOIN order_items oi USING (order_id)
      WHERE o.order_status = 'delivered' GROUP BY 1) rv USING (campaign_id)
GROUP BY 1 ORDER BY roi_pct DESC;
