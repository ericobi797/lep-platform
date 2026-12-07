# Domain models live in their own apps:
#   apps/countries/  - Country, CountryConfiguration, District, Program, scoping
#   apps/accounts/   - UserProfile (role + country assignment)
#   apps/records/    - BeneficiaryRecord
# `core` keeps the shared UI pages (dashboard, login, health check).
