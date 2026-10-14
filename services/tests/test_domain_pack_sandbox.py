"""Tests for domain pack sandbox."""
from services.runtime.domain_pack_sandbox import DomainPackSandbox
from services.sdk.domain_pack.core import DomainPack


class TestSandbox:
    def test_valid_pack_passes(self):
        sb = DomainPackSandbox()
        pack = DomainPack(name="x", version="1", vertical="v",
                          redactor={"patterns": []}, templates=[{"nodes": [], "edges": []}])
        result = sb.test_pack(pack)
        assert result.passed

    def test_invalid_pack_fails(self):
        sb = DomainPackSandbox()
        pack = DomainPack(name="", version="", vertical="")
        result = sb.test_pack(pack)
        assert not result.passed

    def test_cost_cap_exceeded(self):
        sb = DomainPackSandbox(cost_cap_tokens=50)
        nodes = [{"id": str(i), "type": "transform"} for i in range(10)]
        pack = DomainPack(name="x", version="1", vertical="v",
                          redactor={"patterns": []}, templates=[{"nodes": nodes, "edges": []}])
        result = sb.test_pack(pack)
        assert not result.passed

    def test_traces_recorded(self):
        sb = DomainPackSandbox()
        pack = DomainPack(name="x", version="1", vertical="v",
                          redactor={"patterns": []}, templates=[{"nodes": [], "edges": []}])
        result = sb.test_pack(pack)
        assert "sandbox_complete" in result.execution_traces

    def test_results_accumulated(self):
        sb = DomainPackSandbox()
        pack = DomainPack(name="x", version="1", vertical="v",
                          redactor={"patterns": []}, templates=[{"nodes": [], "edges": []}])
        sb.test_pack(pack)
        sb.test_pack(pack)
        assert len(sb.results) == 2
