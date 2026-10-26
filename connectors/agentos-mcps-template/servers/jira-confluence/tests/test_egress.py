"""Egress guard (spec mcp-enabler R-12): dangerous base URLs stop the server at start-up;
upstream-supplied links are reduced to a path on the configured origin or refused."""
from __future__ import annotations

import pytest
import server as jc
from egress import EgressConfigError, check_base_url, parse_allowed_hosts, same_origin_path

HOSTS = frozenset({"jira.test", "wiki.test", "minio.agentos.svc.cluster.local",
                   "127.0.0.1", "10.0.0.5", "169.254.169.254", "::ffff:127.0.0.1",
                   "localhost", "::1"})


@pytest.mark.parametrize("url", [
    "http://jira.test",                       # plain http outside the cluster
    "ftp://jira.test",                        # wrong scheme
    "https://127.0.0.1",                      # loopback
    "https://10.0.0.5",                       # private
    "https://169.254.169.254",                # link-local / cloud metadata
    "https://[::ffff:127.0.0.1]",             # IPv4-mapped IPv6 loopback
    "https://[::1]",                          # IPv6 loopback
    "https://localhost",                      # loopback by name
    "https://user:pw@jira.test",              # credentials in the URL
    "https://jira.test/?next=x",              # query
    "https://other.test",                     # not allow-listed
    "",                                       # empty
])
def test_dangerous_base_urls_are_refused(url):
    with pytest.raises(EgressConfigError):
        check_base_url(url, HOSTS, what="--jira-url")


def test_allowed_base_urls():
    assert check_base_url("https://JIRA.test/jira/", HOSTS, what="x").url == \
        "https://jira.test/jira"
    assert check_base_url("http://minio.agentos.svc.cluster.local:9000", HOSTS,
                          what="x").url == "http://minio.agentos.svc.cluster.local:9000"


def test_no_allow_list_means_no_egress():
    with pytest.raises(EgressConfigError):
        parse_allowed_hosts(" , ")


def test_server_refuses_to_start_on_a_bad_url():
    with pytest.raises(EgressConfigError):
        jc.create_app(mock=False, jira_url="https://169.254.169.254",
                      confluence_url="https://wiki.test", artifact_url="https://a.test",
                      allowed_hosts="169.254.169.254,wiki.test,a.test")
    with pytest.raises(SystemExit):
        jc.create_app(mock=False, jira_url="https://jira.test")


def test_same_origin_path():
    o = check_base_url("https://jira.test/jira", HOSTS, what="x")
    pre = "/secure/attachment/"
    assert same_origin_path("https://jira.test/jira/secure/attachment/1/a.png", o,
                            prefix=pre) == "/secure/attachment/1/a.png"
    for bad in ["https://evil.test/jira/secure/attachment/1/a",       # other host
                "http://jira.test/jira/secure/attachment/1/a",        # scheme downgrade
                "https://jira.test:8443/jira/secure/attachment/1/a",  # other port
                "https://jira.test/jira/rest/api/2/myself",           # outside prefix
                "https://jira.test/jira/secure/attachment/%2e%2e/x",  # encoded traversal
                "https://jira.test/jira/secure/attachment/1/a?x=1",   # query not allowed
                "https://u:p@jira.test/jira/secure/attachment/1/a"]:  # userinfo
        assert same_origin_path(bad, o, prefix=pre) is None, bad
    art = check_base_url("http://minio.agentos.svc.cluster.local:9000", HOSTS, what="x")
    assert same_origin_path("http://minio.agentos.svc.cluster.local:9000/b/k?X-Sig=1", art,
                            allow_query=True) == "/b/k?X-Sig=1"
