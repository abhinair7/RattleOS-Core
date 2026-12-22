"""Only public verification uses local keys in the operational profile."""

import hashlib, time, secrets
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, rsa, padding, utils
from cryptography.exceptions import InvalidSignature
from .core import canonical, require


def verify(port, key, message, signature):
    if len(message) > 1048576:
        return False
    digest = hashes.SHA256()
    try:
        if isinstance(key, rsa.RSAPublicKey):
            if (
                key.key_size != 4096
                or key.public_numbers().e != 65537
                or len(signature) != 512
            ):
                return False
            key.verify(
                signature,
                message,
                padding.PSS(mgf=padding.MGF1(digest), salt_length=32),
                digest,
            )
            return (
                port.call(
                    "verify_rsa_signature",
                    key.key_size,
                    65537,
                    32,
                    len(signature),
                    len(message),
                    1048576,
                    1,
                )
                == 1
            )
        if (
            isinstance(key, ec.EllipticCurvePublicKey)
            and isinstance(key.curve, ec.SECP256R1)
            and len(signature) == 64
        ):
            pair = utils.encode_dss_signature(
                int.from_bytes(signature[:32], "big"),
                int.from_bytes(signature[32:], "big"),
            )
            key.verify(pair, message, ec.ECDSA(digest))
            return (
                port.call(
                    "verify_ecc_signature",
                    256,
                    len(signature),
                    len(message),
                    1048576,
                    1,
                    1,
                )
                == 1
            )
    except (ValueError, InvalidSignature):
        return False
    return False


class Appraiser:
    """Relying party for signed decisions by a pinned independent verifier."""

    def __init__(self, port, key):
        self.port, self.key, self.pending = port, key, {}

    def challenge(self, identity, measurement, channel, devices):
        token = secrets.token_hex(32)
        self.pending[token] = (
            identity,
            measurement,
            channel,
            sorted(devices),
            int(time.time()) + 60,
        )
        return token

    def consume(self, report, signature):
        require(
            verify(
                self.port,
                self.key,
                b"RattleOS.Attestation.v1\x00" + canonical(report),
                signature,
            )
        )
        expected = self.pending.pop(report["challenge"], None)
        require(expected is not None)
        identity, measurement, channel, devices, deadline = expected
        require(
            report["identity"] == identity
            and report["measurement"] == measurement
            and report["channel"] == channel
            and sorted(report["devices"]) == devices
            and report["debug"] is False
        )
        require(report["expires"] <= deadline)
        nonce = int(report["challenge"][:16], 16)
        tag = int(hashlib.sha256(measurement.encode()).hexdigest()[:16], 16)
        require(
            self.port.call(
                "appraise_worker",
                nonce,
                nonce,
                int(time.time()),
                report["expires"],
                tag,
                tag,
                1,
                1,
            )
        )
        return report["expires"]
