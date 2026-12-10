"""Dataset-specific contracts for real and synthetic sources (pure Python, no Spark).

These contracts define *what* may be computed for a dataset and *when* (chronology, eligibility,
units, response shape). They are verified on project-authored synthetic fixtures. Running them on
real FreshRetailNet-LT rows inside the Spark/API runtime stays blocked by
`pipelines.adapters.freshretailnet.require_real_data_runtime_clearance()`.
"""
