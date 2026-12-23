# Security Vulnerabilities

Our policy for security related issues is to fix related issues within our power on the most recent major release.

## Versioning

Versioning follows [PEP440](https://peps.python.org/pep-0440/): `major.minior.patch`.

Versions | Description
-------- | -----------
Major    | This reserved for releases that introduce breaking features.
Minor    | This reserved for releases that introduce new functionality.
Patch    | This is reserved for releases that only include bug fixes.

Example

```
8.0
8.1
8.1.3
```

## What Is Not Considered a Vulnerability

Brace expansion is recursive by nature, and Bracex intentionally uses a recursive parser. Deeply nested patterns, such
as `'{' * 10000`, will exceed Python's recursion limit and raise a `RecursionError`. This is expected behavior: the
recursion limit is the safeguard against stack overflow, and the exception can be caught like any other. Applications
that expand untrusted patterns should be prepared to handle it.

Crashes that require raising Python's recursion limit, or running on threads with a small stack (such as the default
on musl/Alpine) without lowering the recursion limit to match, are considered a configuration issue and not a
vulnerability in Bracex.

Recursion errors that are not caused by deeply nested braces may still be a bug and are worth reporting.

## Create Security Vulnerability Report

If you have found a security vulnerability, you can create a draft "security advisory" on the GitHub repository,
[instructions here](https://docs.github.com/en/code-security/security-advisories/repository-security-advisories/creating-a-repository-security-advisory).
Such advisories are kept private as the issue is explored.

## Security Vulnerability Workflow

We will strive to acknowledge the report in about two business days.

Reports will be kept private until the issue is properly understood.

If the report is accepted we will notify Tidelift (who we've partnered with), request a CVE from GitHub, and work with
the reporter to find a resolution. Work will be done privately.

The fix, announcement, and release will be negotiated with the reporter.

Afterwards, a release will be made and the vulnerability will be made public as close to each other as possible.
