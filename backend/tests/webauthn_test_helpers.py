"""Cryptographic WebAuthn (ECDSA P-256) test helper for real py_webauthn verification."""

from __future__ import annotations

import hashlib
import json
import struct

import cbor2
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url


class SoftwareWebAuthnAuthenticator:
    """In-memory FIDO2/WebAuthn authenticator for real backend py_webauthn tests."""

    def __init__(self, *, rp_id: str = "localhost", origin: str = "http://localhost:5173") -> None:
        self.rp_id = rp_id
        self.origin = origin
        self.private_key = ec.generate_private_key(ec.SECP256R1())
        self.credential_id = hashlib.sha256(
            self.private_key.public_key().public_numbers().x.to_bytes(32, "big")
        ).digest()
        self.sign_count = 0

    def create_registration_credential(self, options: dict) -> dict:
        challenge_b64 = options["challenge"]
        client_data = {
            "type": "webauthn.create",
            "challenge": challenge_b64,
            "origin": self.origin,
            "crossOrigin": False,
        }
        client_data_bytes = json.dumps(client_data, separators=(",", ":")).encode("utf-8")

        pub_nums = self.private_key.public_key().public_numbers()
        cose_key = {
            1: 2,  # kty: EC2
            3: -7,  # alg: ES256
            -1: 1,  # crv: P-256
            -2: pub_nums.x.to_bytes(32, "big"),
            -3: pub_nums.y.to_bytes(32, "big"),
        }
        cose_bytes = cbor2.dumps(cose_key)

        rp_id_hash = hashlib.sha256(self.rp_id.encode("utf-8")).digest()
        flags = 0x45  # UP (0x01) | UV (0x04) | AT (0x40)
        self.sign_count += 1
        aaguid = b"\x00" * 16
        cred_len = struct.pack(">H", len(self.credential_id))
        auth_data = (
            rp_id_hash
            + struct.pack(">BI", flags, self.sign_count)
            + aaguid
            + cred_len
            + self.credential_id
            + cose_bytes
        )
        attestation_obj = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth_data})
        cred_id_b64 = bytes_to_base64url(self.credential_id)
        return {
            "id": cred_id_b64,
            "rawId": cred_id_b64,
            "type": "public-key",
            "response": {
                "clientDataJSON": bytes_to_base64url(client_data_bytes),
                "attestationObject": bytes_to_base64url(attestation_obj),
                "transports": ["internal"],
            },
            "authenticatorAttachment": "platform",
        }

    def create_assertion_credential(self, options: dict) -> dict:
        challenge_b64 = options["challenge"]
        # Validate challenge decodes cleanly
        _ = base64url_to_bytes(challenge_b64)
        client_data = {
            "type": "webauthn.get",
            "challenge": challenge_b64,
            "origin": self.origin,
            "crossOrigin": False,
        }
        client_data_bytes = json.dumps(client_data, separators=(",", ":")).encode("utf-8")
        client_data_hash = hashlib.sha256(client_data_bytes).digest()

        rp_id_hash = hashlib.sha256(self.rp_id.encode("utf-8")).digest()
        flags = 0x05  # UP (0x01) | UV (0x04)
        self.sign_count += 1
        auth_data = rp_id_hash + struct.pack(">BI", flags, self.sign_count)
        signature = self.private_key.sign(auth_data + client_data_hash, ec.ECDSA(hashes.SHA256()))

        cred_id_b64 = bytes_to_base64url(self.credential_id)
        return {
            "id": cred_id_b64,
            "rawId": cred_id_b64,
            "type": "public-key",
            "response": {
                "clientDataJSON": bytes_to_base64url(client_data_bytes),
                "authenticatorData": bytes_to_base64url(auth_data),
                "signature": bytes_to_base64url(signature),
                "userHandle": "",
            },
            "authenticatorAttachment": "platform",
        }
