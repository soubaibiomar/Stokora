"""Standards-based HS256 JWT authentication and server-derived ABAC/RBAC authorization."""

import base64
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
import re
import time

from fastapi import Depends, HTTPException, Request

ALLOWED_ROLES = {"analyst", "approver", "admin"}
APPROVER_ROLES = {"approver", "admin"}
PRODUCT_ID = re.compile(r"[A-Za-z0-9_:-]{1,64}")


@dataclass(frozen=True)
class PrincipalContext:
    sub: str
    tenant_id: str
    roles: tuple[str, ...]
    allowed_sites: tuple[str, ...]  # empty tuple => all sites within tenant_id
    allowed_datasets: tuple[str, ...]  # empty tuple => any committed synthetic dataset for tenant_id
    allowed_products: tuple[str, ...] | None = ()  # None denotes an explicit unrestricted grant.


def _b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64u_decode(seg: str) -> bytes:
    pad = "=" * (-len(seg) % 4)
    return base64.urlsafe_b64decode(seg + pad)


def load_jwt_secret() -> bytes:
    secret = os.environ.get("STOKORA_API_JWT_SECRET", "")
    if not secret:
        secret_file = os.environ.get("STOKORA_API_JWT_SECRET_FILE", "")
        if secret_file and os.path.isfile(secret_file):
            with open(secret_file, "r", encoding="utf-8") as f:
                secret = f.read().strip()
    if len(secret) < 32:
        raise RuntimeError("STOKORA_API_JWT_SECRET must be set and at least 32 characters")
    return secret.encode("utf-8")


def issue_token(claims: dict, secret: bytes) -> str:
    """Create a compact HS256 JWT (used by isolated qualification tests)."""
    header = _b64u_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
    payload = _b64u_encode(json.dumps(claims, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    signing_input = f"{header}.{payload}".encode("ascii")
    sig = _b64u_encode(hmac.new(secret, signing_input, hashlib.sha256).digest())
    return f"{header}.{payload}.{sig}"


def verify_token(token: str, secret: bytes, *, now_ts: int | None = None) -> PrincipalContext:
    parts = token.split(".")
    if len(parts) != 3:
        raise HTTPException(status_code=401, detail={"code": "invalid_token", "message": "Malformed bearer token"})
    try:
        header = json.loads(_b64u_decode(parts[0]).decode("utf-8"))
        if header.get("alg") != "HS256":
            raise ValueError("unsupported_alg")
        signing_input = f"{parts[0]}.{parts[1]}".encode("ascii")
        expected_sig = _b64u_encode(hmac.new(secret, signing_input, hashlib.sha256).digest())
        if not hmac.compare_digest(expected_sig, parts[2]):
            raise ValueError("bad_signature")
        claims = json.loads(_b64u_decode(parts[1]).decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=401, detail={"code": "invalid_token", "message": "Token verification failed"})

    now = int(time.time()) if now_ts is None else now_ts
    exp = claims.get("exp")
    if not isinstance(exp, int) or exp <= now:
        raise HTTPException(status_code=401, detail={"code": "token_expired", "message": "Token has expired"})
    nbf = claims.get("nbf")
    if nbf is not None and (not isinstance(nbf, int) or nbf > now):
        raise HTTPException(status_code=401, detail={"code": "token_not_active", "message": "Token not yet valid"})

    sub = claims.get("sub")
    tenant_id = claims.get("tenant_id")
    roles = claims.get("roles")
    if not isinstance(sub, str) or not sub or not isinstance(tenant_id, str) or not tenant_id:
        raise HTTPException(status_code=401, detail={"code": "invalid_claims", "message": "Missing subject or tenant claim"})
    if not isinstance(roles, list) or not roles or not all(isinstance(r, str) for r in roles):
        raise HTTPException(status_code=403, detail={"code": "role_denied", "message": "Missing required role claim"})
    if not any(r in ALLOWED_ROLES for r in roles):
        raise HTTPException(status_code=403, detail={"code": "role_denied", "message": "Insufficient role for analytical API"})

    sites = claims.get("sites", [])
    datasets = claims.get("datasets", [])
    products = claims.get("products", [])
    if not isinstance(sites, list) or not all(isinstance(s, str) for s in sites):
        raise HTTPException(status_code=403, detail={"code": "invalid_scope", "message": "Invalid site scope claim"})
    if not isinstance(datasets, list) or not all(isinstance(d, str) for d in datasets):
        raise HTTPException(status_code=403, detail={"code": "invalid_scope", "message": "Invalid dataset scope claim"})
    if not isinstance(products, list) or len(products) > 5000 or not (products == ["*"] or all(isinstance(p, str) and PRODUCT_ID.fullmatch(p) for p in products)):
        raise HTTPException(status_code=403, detail={"code": "invalid_scope", "message": "Invalid product scope claim"})

    policy = os.environ.get("STOKORA_AUTHORIZATION_FILE")
    if policy:
        try:
            with open(policy, encoding="utf-8") as stream:
                grants = json.load(stream)[tenant_id][sub]
            issued = claims.get("iat")
            cutoff = grants["revoked_through"]
            active = (grants["enabled"] is True and type(issued) is int and type(cutoff) is int
                      and 0 <= cutoff < issued <= now and all(
                          isinstance(grants[key], list) and sorted(grants[key]) == sorted(claims[key])
                          for key in ("roles", "sites", "products", "datasets")))
        except (OSError, ValueError, TypeError, KeyError):
            active = False
        if not active:
            raise HTTPException(status_code=403, detail={"code": "authorization_revoked",
                                                        "message": "Current permissions require reauthentication"})

    return PrincipalContext(
        sub=sub,
        tenant_id=tenant_id,
        roles=tuple(sorted(set(roles))),
        allowed_sites=tuple(sorted(set(sites))),
        allowed_datasets=tuple(sorted(set(datasets))),
        allowed_products=None if products == ["*"] else tuple(sorted(set(products))),
    )


def get_principal(request: Request) -> PrincipalContext:
    # Never trust client-supplied tenant_id query parameter as proof of authorization!
    if "tenant_id" in request.query_params:
        raise HTTPException(status_code=403, detail={"code": "tenant_override_forbidden", "message": "Tenant scope is derived strictly from authenticated token"})
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail={"code": "missing_token", "message": "Authorization Bearer token required"})
    token = auth_header[7:].strip()
    if not token:
        raise HTTPException(status_code=401, detail={"code": "missing_token", "message": "Empty bearer token"})
    return verify_token(token, request.app.state.jwt_secret)


def enforce_site_scope(principal: PrincipalContext, requested_site: str | None) -> str | None:
    if requested_site is not None and principal.allowed_sites and requested_site not in principal.allowed_sites:
        raise HTTPException(status_code=403, detail={"code": "site_scope_denied", "message": "Requested site is outside authorized scope"})
    return requested_site


def enforce_product_scope(principal: PrincipalContext, requested_product: str | None) -> str | None:
    if requested_product is not None and principal.allowed_products is not None and requested_product not in principal.allowed_products:
        raise HTTPException(status_code=403, detail={"code": "product_scope_denied", "message": "Requested product is outside authorized scope"})
    return requested_product


def enforce_products_scope(principal: PrincipalContext, product_ids) -> None:
    if principal.allowed_products is not None and not set(product_ids).issubset(principal.allowed_products):
        raise HTTPException(status_code=403, detail={"code": "product_scope_denied", "message": "Requested products are outside authorized scope"})


def enforce_dataset_scope(principal: PrincipalContext, dataset: str) -> None:
    if principal.allowed_datasets and dataset not in principal.allowed_datasets:
        raise HTTPException(status_code=403, detail={"code": "dataset_scope_denied", "message": "Dataset is outside authorized scope"})


def enforce_approver_role(principal: PrincipalContext) -> None:
    if not any(r in APPROVER_ROLES for r in principal.roles):
        raise HTTPException(
            status_code=403,
            detail={"code": "approval_role_required", "message": "Only explicitly authorized approvers or admins may approve or reject decisions"},
        )


def enforce_csrf_for_browser_write(request: Request) -> None:
    """Reject cross-site browser state-changing requests lacking JSON content-type or X-Requested-With."""
    origin = request.headers.get("Origin")
    if origin:
        ctype = (request.headers.get("Content-Type") or "").lower()
        xrw = request.headers.get("X-Requested-With")
        if "application/json" not in ctype and not xrw:
            raise HTTPException(
                status_code=403,
                detail={"code": "csrf_check_failed", "message": "State-changing browser request requires application/json or X-Requested-With"},
            )
