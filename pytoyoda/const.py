"""Toyota Connected Services API constants."""

# Misc
# The gateway checks both: since 2026-12-16 it rejects requests without
# x-osname ("Missing required field: x-osname") and rejects older app versions
# ("2.14.0 is not allowed"). CLIENT_VERSION is also the HMAC key for
# x-client-ref. See https://github.com/pytoyoda/pytoyoda/issues/378.
CLIENT_VERSION = "2.26.1"
CLIENT_OS_NAME = "Android"

# API URLs
API_BASE_URL = "HTTPS://ctpa-oneapi.tceu-ctp-prd.toyotaconnectedeurope.io"

# Toyota / Lexus OAuth credentials
TOYOTA_CLIENT_ID = "oneapp"
TOYOTA_REDIRECT_URI = "com.toyota.oneapp:/oauth2Callback"
TOYOTA_BASIC_AUTH = "basic b25lYXBwOm9uZWFwcA=="
TOYOTA_JWT_AUDIENCE = "oneappsdkclient"

# Toyota / Lexus auth URLs (realm: tme)
ACCESS_TOKEN_URL = (
    "HTTPS://b2c-login.toyota-europe.com/oauth2/realms/root/realms/tme/access_token"  # noqa : S105
)
AUTHENTICATE_URL = "HTTPS://b2c-login.toyota-europe.com/json/realms/root/realms/tme/authenticate?authIndexType=service&authIndexValue=oneapp"
AUTHORIZE_URL = "HTTPS://b2c-login.toyota-europe.com/oauth2/realms/root/realms/tme/authorize?client_id=oneapp&scope=openid+profile+write&response_type=code&redirect_uri=com.toyota.oneapp:/oauth2Callback&code_challenge=plain&code_challenge_method=plain"

# Subaru OAuth credentials
SUBARU_CLIENT_ID = "8c4921b0b08901fef389ce1af49c4e10.subaru.com"
SUBARU_REDIRECT_URI = "com.subaru.oneapp:/oauth2Callback"
SUBARU_BASIC_AUTH = "basic OGM0OTIxYjBiMDg5MDFmZWYzODljZTFhZjQ5YzRlMTAuc3ViYXJ1LmNvbTpJaGNkcjV4YmhIYlRSMk9aOGdRa3YyNTZicmhTYjc="  # noqa: E501
SUBARU_JWT_AUDIENCE = "8c4921b0b08901fef389ce1af49c4e10.subaru.com"

# Subaru auth URLs (realm: alliance-subaru)
SUBARU_ACCESS_TOKEN_URL = "HTTPS://b2c-login.toyota-europe.com/oauth2/realms/root/realms/alliance-subaru/access_token"  # noqa : S105
SUBARU_AUTHENTICATE_URL = "HTTPS://b2c-login.toyota-europe.com/json/realms/root/realms/alliance-subaru/authenticate?authIndexType=service&authIndexValue=oneapp"
SUBARU_AUTHORIZE_URL = "HTTPS://b2c-login.toyota-europe.com/oauth2/realms/root/realms/alliance-subaru/authorize?client_id=8c4921b0b08901fef389ce1af49c4e10.subaru.com&scope=openid+profile+write&response_type=code&redirect_uri=com.subaru.oneapp:/oauth2Callback&code_challenge=plain&code_challenge_method=plain"

# Endpoint URLs
CUSTOMER_ACCOUNT_ENDPOINT = "TBD"
VEHICLE_ASSOCIATION_ENDPOINT = "/v1/vehicle-association/vehicle"
VEHICLE_GUID_ENDPOINT = "/v2/vehicle/guid"
VEHICLE_LOCATION_ENDPOINT = "/v1/location"
VEHICLE_HEALTH_STATUS_ENDPOINT = "/v1/vehiclehealth/status"
# Migrated 2026-07: Toyota retired /v1/global/remote/status (now fenced behind
# AWS SigV4 -> returns APIGW-403). The live app reads status from /v1/vehicle/status
# on the plain-Bearer authorizer. Const name kept to avoid churn in api.py.
VEHICLE_GLOBAL_REMOTE_STATUS_ENDPOINT = "/v1/vehicle/status"
# Migrated 2026-07: the status wake moved off the retired /v1/global/remote/*
# family (now SigV4-fenced -> APIGW-403) to the plain-Bearer /v1/remote/* refresh
# namespace, mirroring the already-migrated climate wake. The new route takes no
# body (vin header only) and returns payload.returnCode "000000" on accept.
# Const name kept to avoid churn in api.py.
VEHICLE_GLOBAL_REMOTE_REFRESH_STATUS_ENDPOINT = "/v1/remote/status"
# Migrated 2026-09: Toyota retired /v1/global/remote/electric/status (now
# fenced behind AWS SigV4 -> APIGW-403), mirroring the already-migrated
# /v1/vehicle/status and /v1/vehicle/climate-* read routes. The MyToyota app
# reads electric status from /v1/vehicle/electric/status on the plain-******
# namespace. The realtime-status wake moved to /v2/remote/electric/realtime-status
# (the old route still answers); the command route is left untouched.
# Const name kept to avoid churn in api.py.
VEHICLE_GLOBAL_REMOTE_ELECTRIC_STATUS_ENDPOINT = "/v1/vehicle/electric/status"
VEHICLE_GLOBAL_REMOTE_ELECTRIC_REALTIME_STATUS_ENDPOINT = (
    "/v2/remote/electric/realtime-status"
)
VEHICLE_GLOBAL_REMOTE_ELECTRIC_CONTROL_ENDPOINT = "/v1/global/remote/electric/command"
VEHICLE_GLOBAL_REMOTE_ELECTRIC_SCHEDULE_ENDPOINT = (
    "/v1/global/remote/electric/charging-schedule"
)
VEHICLE_TELEMETRY_ENDPOINT = "/v3/telemetry"
VEHICLE_NOTIFICATION_HISTORY_ENDPOINT = "/v2/notification/history"
# Since 2026-09-30 the list endpoint no longer returns per-trip routes (the
# `route` query parameter is ignored); routes come from the detail endpoint.
VEHICLE_TRIPS_ENDPOINT = "/v1/trips?from={from_date}&to={to_date}&summary={summary}&limit={limit}&offset={offset}"  # noqa: E501
VEHICLE_TRIP_DETAIL_ENDPOINT = "/v1/trips/{trip_id}"
VEHICLE_SERVICE_HISTORY_ENDPONT = "/v1/servicehistory/vehicle/summary"
# Migrated 2026-07: Toyota retired the /v1/global/remote/climate-* read routes
# (now behind AWS SigV4 -> APIGW-403). The live MyToyota app reads climate from
# the plain-Bearer /v1/vehicle/climate-* namespace and wakes via /v1/remote/*.
# Actuation (climate-control) moved to POST /v2/remote/climate-control with a new
# unified body (V2RemoteClimateControlRequest: command start/stop + temperature +
# heating/seat options + saveSettings) replacing the old settings-PUT + control-POST.
VEHICLE_CLIMATE_CONTROL_ENDPOINT = "/v2/remote/climate-control"
VEHICLE_CLIMATE_SETTINGS_ENDPOINT = "/v1/vehicle/climate-settings"
VEHICLE_CLIMATE_STATUS_ENDPOINT = "/v1/vehicle/climate-status"
VEHICLE_CLIMATE_STATUS_REFRESH_ENDPOINT = "/v1/remote/refresh-climate-status"
VEHICLE_COMMAND_ENDPOINT = "/v1/global/remote/command"

# Units
KILOMETERS_UNIT = "km"
MILES_UNIT = "mi"
L_TO_MPG_FACTOR = 235.215
ML_TO_L_FACTOR = 1000.0
ML_TO_GAL_FACTOR = 3785.0
KM_TO_MILES_FACTOR = 0.621371192
MILES_TO_KM_FACTOR = 1.60934
