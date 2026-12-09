# STOKORA — UI redesign API overlay (narrow, reviewed code-only change).
# Base: the qualified STEP 11 API image (stokora-api:step11-s1, image id ed19a6841065…).
# Only two Python modules are replaced; no package, OS layer, dependency or runtime setting changes.
#   - services/api/serving.py : query_sales_summary, query_inventory_trend, inventory sort whitelist
#   - services/api/app.py     : GET /api/v1/sales/summary, GET /api/v1/inventory/trend, sort_by/sort_dir
FROM stokora-api:step11-s1
COPY --chmod=0444 services/api/serving.py /app/services/api/serving.py
COPY --chmod=0444 services/api/app.py /app/services/api/app.py
USER 1002:1002
