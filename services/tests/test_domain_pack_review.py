"""Tests for domain pack review queue."""
from services.api.routes_domain_pack_review import DomainPackReviewQueue


class TestReviewQueue:
    def test_submit(self):
        q = DomainPackReviewQueue()
        item = q.submit("my_pack", "user1")
        assert item.status == "pending"

    def test_get_queue(self):
        q = DomainPackReviewQueue()
        q.submit("p1", "u1")
        q.submit("p2", "u2")
        assert len(q.get_queue()) == 2

    def test_approve(self):
        q = DomainPackReviewQueue()
        item = q.submit("p1", "u1")
        approved = q.approve(item.id, "reviewer1")
        assert approved.status == "approved"
        assert len(q.get_queue()) == 0

    def test_reject(self):
        q = DomainPackReviewQueue()
        item = q.submit("p1", "u1")
        rejected = q.reject(item.id, "reviewer1", "needs fixes")
        assert rejected.status == "rejected"
        assert rejected.reason == "needs fixes"

    def test_audit_log(self):
        q = DomainPackReviewQueue()
        item = q.submit("p1", "u1")
        q.approve(item.id, "r1")
        assert len(q.audit_log) == 2
