"""Resolve a client only through explicitly configured IP/CIDR proxies."""

from ipaddress import ip_address, ip_network

from starlette.requests import Request


def client_ip(request: Request, trusted_proxies: list[str]) -> str:
    peer = request.client.host if request.client else "unknown"
    try:
        address = ip_address(peer)
        networks = [ip_network(value, strict=False) for value in trusted_proxies]
    except ValueError:
        return peer

    def trusted(value):
        return any(value in network for network in networks)

    if not trusted(address):
        return str(address)
    forwarded = request.headers.getlist("x-forwarded-for")
    if not forwarded:
        return str(address)
    chain = [value.strip() for header in forwarded for value in header.split(",")]
    for candidate in reversed(chain):
        if not trusted(address):
            break
        try:
            address = ip_address(candidate)
        except ValueError:
            # A malformed hop inside the trusted portion cannot identify a
            # client. Untrusted prefixes are never parsed after the walk stops.
            return peer
    return str(address)
