"""JWT token helpers binding company_id and portal_scope claims."""

from __future__ import annotations

from drf_spectacular.extensions import OpenApiAuthenticationExtension
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.tokens import RefreshToken

from apps.rbac.services import get_user_role_names


class PortalJWTAuthenticationExtension(OpenApiAuthenticationExtension):
    target_class = "apps.accounts.tokens.PortalJWTAuthentication"
    name = "BearerAuth"

    def get_security_definition(self, auto_schema):
        return {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "JWT",
        }


def issue_portal_tokens(user, portal_scope: str) -> dict[str, str]:
    """Issue rotated JWT access/refresh pair with server-trusted tenant & portal claims."""
    refresh = RefreshToken.for_user(user)
    refresh["portal_scope"] = portal_scope
    refresh["company_id"] = str(user.company_id) if user.company_id else None
    refresh["email"] = user.email
    refresh["full_name"] = user.full_name
    refresh["roles"] = get_user_role_names(user)
    return {
        "refresh": str(refresh),
        "access": str(refresh.access_token),
    }


class PortalJWTAuthentication(JWTAuthentication):
    """Validates that token portal_scope and company_id match the persisted User record."""

    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        token_scope = validated_token.get("portal_scope")
        token_company = validated_token.get("company_id")
        actual_company = str(user.company_id) if user.company_id else None

        if token_scope and token_scope != user.portal_type:
            raise AuthenticationFailed("Token portal scope mismatch.")
        if token_company != actual_company:
            raise AuthenticationFailed("Token tenant scope mismatch.")
        if user.company_id and not user.company.is_active:
            raise AuthenticationFailed("Company tenant is inactive.")
        return user
