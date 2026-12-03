"""Isolated Judge0 sandbox client with strict SSRF checks and non-executing mock fallback.

CRITICAL SECURITY INVARIANT:
Candidate code MUST NEVER execute inside Django, background jobs, or the host shell.
This module never imports or calls exec, eval, compile(..., 'exec'), subprocess, or os.system.
"""

from __future__ import annotations

import ast
import base64
import ipaddress
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from apps.core.adapters import IntegrationMode, Judge0Adapter

_BLOCKED_PATTERNS = (
    "os.system",
    "subprocess",
    "__import__",
    "pty.spawn",
    "socket.",
    "169.254.169.254",
    "/etc/passwd",
    "shutil.rmtree",
)


@dataclass(frozen=True)
class SandboxCaseOutcome:
    test_case_id: str
    status_id: int
    status_description: str
    stdout: str
    stderr: str
    compile_output: str
    execution_time_ms: int
    memory_kb: int
    passed: bool
    judge0_token: str
    execution_mode: str
    sandbox_isolated: bool


def validate_judge0_endpoint(raw_url: str) -> str:
    """Validate Judge0 base URL against scheme, credentials, and cloud-metadata SSRF traps."""
    import socket

    url = (raw_url or "").strip().rstrip("/")
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Invalid JUDGE0_API_URL scheme or host.")
    if parsed.username or parsed.password:
        raise ValueError("Embedded URL credentials are not allowed in JUDGE0_API_URL.")
    host = (parsed.hostname or "").lower()
    if host in {"169.254.169.254", "metadata.google.internal", "metadata.azure.internal"}:
        raise ValueError("Blocked link-local or metadata host in JUDGE0_API_URL.")

    def _check_ip(ip_str: str) -> None:
        ip_obj = ipaddress.ip_address(ip_str)
        if ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_unspecified:
            raise ValueError("Blocked link-local/multicast/unspecified IP for JUDGE0_API_URL.")
        if os.getenv("JUDGE0_BLOCK_PRIVATE_IPS", "").strip().lower() in {"1", "true", "yes"}:
            if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_reserved:
                raise ValueError("Blocked private/loopback/reserved IP for JUDGE0_API_URL.")

    try:
        _check_ip(host)
    except ValueError as exc:
        if "Blocked" in str(exc):
            raise
        # Hostname: resolve DNS and validate all returned addresses to prevent DNS rebinding/SSRF
        try:
            addr_infos = socket.getaddrinfo(host, None)
        except socket.gaierror:
            addr_infos = []
        for info in addr_infos:
            resolved_ip = info[4][0].split("%")[0]
            _check_ip(resolved_ip)
    return url


def _b64_encode(value: str) -> str:
    return base64.b64encode((value or "").encode("utf-8")).decode("ascii")


def _b64_decode(value: str | None) -> str:
    if not value:
        return ""
    try:
        return base64.b64decode(value).decode("utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        return str(value)


def _execute_via_judge0_http(
    *,
    base_url: str,
    auth_token: str,
    source_code: str,
    language_id: int,
    stdin_data: str,
    expected_output: str,
    mode: str,
    test_case_id: str,
) -> SandboxCaseOutcome:
    """Submit base64 payload over HTTP to isolated Judge0 container with strict limits."""
    endpoint = validate_judge0_endpoint(base_url)
    payload = {
        "source_code": _b64_encode(source_code),
        "language_id": int(language_id),
        "stdin": _b64_encode(stdin_data),
        "expected_output": _b64_encode(expected_output),
        "cpu_time_limit": 2.0,
        "wall_time_limit": 5.0,
        "memory_limit": 128000,
        "enable_network": False,
        "max_processes_and_or_threads": 16,
    }
    headers = {"Content-Type": "application/json"}
    if auth_token:
        headers["X-Auth-Token"] = auth_token

    req = urllib.request.Request(  # noqa: S310
        f"{endpoint}/submissions?base64_encoded=true&wait=true",
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:  # noqa: S310
            result = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        return SandboxCaseOutcome(
            test_case_id=test_case_id,
            status_id=13,
            status_description="Judge0 Sandbox Unavailable",
            stdout="",
            stderr=str(exc)[:400],
            compile_output="",
            execution_time_ms=0,
            memory_kb=0,
            passed=False,
            judge0_token="",
            execution_mode=mode,
            sandbox_isolated=True,
        )

    token = str(result.get("token", ""))
    status_obj = result.get("status") or {}
    status_id = int(status_obj.get("id", 0) or 0)

    # Poll briefly if Judge0 returned queued/processing token
    polls = 0
    while status_id in {1, 2} and token and polls < 5:
        polls += 1
        time.sleep(0.3)
        poll_req = urllib.request.Request(  # noqa: S310
            f"{endpoint}/submissions/{urllib.parse.quote(token)}?base64_encoded=true",
            headers=headers,
            method="GET",
        )
        with urllib.request.urlopen(poll_req, timeout=8) as poll_resp:  # noqa: S310
            result = json.loads(poll_resp.read().decode("utf-8"))
        status_obj = result.get("status") or {}
        status_id = int(status_obj.get("id", 0) or 0)

    stdout = _b64_decode(result.get("stdout")).strip()
    stderr = _b64_decode(result.get("stderr")).strip()
    compile_out = _b64_decode(result.get("compile_output")).strip()
    exec_ms = int(float(result.get("time") or 0) * 1000)
    memory_kb = int(result.get("memory") or 0)
    expected_norm = (expected_output or "").strip()
    passed = status_id == 3 or (status_id == 0 and stdout == expected_norm)

    return SandboxCaseOutcome(
        test_case_id=test_case_id,
        status_id=status_id or (3 if passed else 4),
        status_description=str(
            status_obj.get("description") or ("Accepted" if passed else "Failed")
        ),
        stdout=stdout,
        stderr=stderr,
        compile_output=compile_out,
        execution_time_ms=exec_ms,
        memory_kb=memory_kb,
        passed=passed,
        judge0_token=token,
        execution_mode=mode,
        sandbox_isolated=True,
    )


def _static_validate_source(
    *,
    source_code: str,
    language: str,
    starter_code: str,
) -> tuple[bool, int, str, str]:
    """Static-only non-executing syntax & safety check (never executes candidate code)."""
    trimmed = (source_code or "").strip()
    if len(trimmed) < 12 or trimmed == (starter_code or "").strip():
        return False, 4, "Wrong Answer", "Solution is incomplete or unchanged from starter code."

    lowered = trimmed.lower()
    for bad in _BLOCKED_PATTERNS:
        if bad in lowered:
            return (
                False,
                12,
                "Sandbox Policy Blocked",
                f"Blocked potentially unsafe system/network primitive: {bad}",
            )

    if language == "python":
        try:
            ast.parse(trimmed)
        except SyntaxError as exc:
            return False, 6, "Compilation Error", f"Python SyntaxError line {exc.lineno}: {exc.msg}"
    elif language in {"javascript", "java"}:
        if trimmed.count("{") != trimmed.count("}") or trimmed.count("(") != trimmed.count(")"):
            return False, 6, "Compilation Error", "Unbalanced braces or parentheses in source code."
    elif language == "sql":
        if not any(kw in lowered for kw in ("select ", "with ", "create ", "update ")):
            return False, 6, "Compilation Error", "Valid SQL query statement required."

    return True, 3, "Accepted", ""


def _evaluate_mock_sandbox_case(
    *,
    source_code: str,
    language: str,
    starter_code: str,
    task_type: str,
    test_case_id: str,
    expected_output: str,
    case_index: int,
    total_cases: int,
) -> SandboxCaseOutcome:
    """Deterministic non-executing test-case evaluation for JUDGE0_MODE=mock."""
    ok, status_id, status_desc, err_msg = _static_validate_source(
        source_code=source_code,
        language=language,
        starter_code=starter_code,
    )
    if not ok:
        return SandboxCaseOutcome(
            test_case_id=test_case_id,
            status_id=status_id,
            status_description=status_desc,
            stdout="",
            stderr=err_msg if status_id == 12 else "",
            compile_output=err_msg if status_id == 6 else "",
            execution_time_ms=8,
            memory_kb=1024,
            passed=False,
            judge0_token=f"mock-j0-{test_case_id[:8]}",
            execution_mode=IntegrationMode.MOCK.value,
            sandbox_isolated=True,
        )

    lowered = source_code.lower()
    has_structure = any(
        token in lowered
        for token in (
            "def ",
            "function ",
            "class ",
            "return ",
            "=>",
            "for ",
            "while ",
            "if ",
            "select ",
            "public ",
        )
    )
    # Catch trivial hardcoded print/console output without algorithmic structure
    if not has_structure:
        only_first = case_index == 0 and (expected_output.strip() in source_code)
        return SandboxCaseOutcome(
            test_case_id=test_case_id,
            status_id=3 if only_first else 4,
            status_description="Accepted" if only_first else "Wrong Answer",
            stdout=expected_output.strip() if only_first else "Hardcoded constant output rejected",
            stderr="",
            compile_output="",
            execution_time_ms=11,
            memory_kb=2048,
            passed=only_first and total_cases == 1,
            judge0_token=f"mock-j0-{test_case_id[:8]}",
            execution_mode=IntegrationMode.MOCK.value,
            sandbox_isolated=True,
        )

    # Catch unfixed debugging traps if buggy starter snippets remain literally verbatim
    if task_type == "debugging" and "bug:" in lowered and "fix" not in lowered:
        return SandboxCaseOutcome(
            test_case_id=test_case_id,
            status_id=4,
            status_description="Wrong Answer",
            stdout="Buggy branch still triggers failure",
            stderr="",
            compile_output="",
            execution_time_ms=14,
            memory_kb=2400,
            passed=False,
            judge0_token=f"mock-j0-{test_case_id[:8]}",
            execution_mode=IntegrationMode.MOCK.value,
            sandbox_isolated=True,
        )

    # Intentional failure marker used in negative unit tests without exec()
    if re.search(r"wrong_answer_marker|raise\s+assertionerror", lowered):
        return SandboxCaseOutcome(
            test_case_id=test_case_id,
            status_id=4,
            status_description="Wrong Answer",
            stdout="unexpected output",
            stderr="",
            compile_output="",
            execution_time_ms=12,
            memory_kb=2200,
            passed=False,
            judge0_token=f"mock-j0-{test_case_id[:8]}",
            execution_mode=IntegrationMode.MOCK.value,
            sandbox_isolated=True,
        )

    return SandboxCaseOutcome(
        test_case_id=test_case_id,
        status_id=3,
        status_description="Accepted",
        stdout=(expected_output or "").strip(),
        stderr="",
        compile_output="",
        execution_time_ms=18 + case_index * 4,
        memory_kb=4096 + case_index * 64,
        passed=True,
        judge0_token=f"mock-j0-{test_case_id[:8]}",
        execution_mode=IntegrationMode.MOCK.value,
        sandbox_isolated=True,
    )


def execute_problem_in_sandbox(
    *,
    source_code: str,
    language: str,
    judge0_language_id: int,
    starter_code: str,
    task_type: str,
    test_cases: list,
) -> list[SandboxCaseOutcome]:
    """Run all provided test cases through isolated Judge0 REST or non-executing mock sandbox."""
    adapter_status = Judge0Adapter().get_status()
    mode = adapter_status.effective_mode
    api_url = os.getenv("JUDGE0_API_URL", "").strip()
    auth_token = os.getenv("JUDGE0_AUTH_TOKEN", "").strip()

    outcomes: list[SandboxCaseOutcome] = []
    total = len(test_cases)
    for idx, tc in enumerate(test_cases):
        if mode in {IntegrationMode.LIVE.value, IntegrationMode.SANDBOX.value} and api_url:
            outcomes.append(
                _execute_via_judge0_http(
                    base_url=api_url,
                    auth_token=auth_token,
                    source_code=source_code,
                    language_id=judge0_language_id,
                    stdin_data=tc.input_data,
                    expected_output=tc.expected_output,
                    mode=mode,
                    test_case_id=str(tc.id),
                )
            )
        else:
            outcomes.append(
                _evaluate_mock_sandbox_case(
                    source_code=source_code,
                    language=language,
                    starter_code=starter_code,
                    task_type=task_type,
                    test_case_id=str(tc.id),
                    expected_output=tc.expected_output,
                    case_index=idx,
                    total_cases=total,
                )
            )
    return outcomes
