"""Regression coverage for the Anguilla business map cron."""
from unittest import TestCase
from unittest.mock import Mock, call, patch

import requests
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from scripts import fetch_anguilla_businesses as cron


LOCATION = {"id": 2, "lat": 18.2, "lon": -63.1, "tags": {"amenity": "cafe"}}


def response(status, payload=None, retry_after=None):
    reply = requests.Response()
    reply.status_code = status
    reply.url = cron.OVERPASS_URL
    if retry_after is not None:
        reply.headers["Retry-After"] = retry_after
    reply.json = Mock(return_value=payload)
    return reply


class BusinessRefreshTest(TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        self.Session = sessionmaker(bind=engine)
        cron.Base.metadata.create_all(engine)
        with self.Session.begin() as session:
            session.add(cron.AnguillaBusiness(
                osm_id="node/1", name="Existing", category="cafe",
                latitude=18.2, longitude=-63.1,
            ))
        for name, value in (("engine", engine), ("Session", self.Session)):
            patcher = patch.object(cron, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        sleeper = patch.object(cron.time, "sleep")
        self.sleep = sleeper.start()
        self.addCleanup(sleeper.stop)

    def ids(self):
        with self.Session() as session:
            return [row.osm_id for row in session.query(cron.AnguillaBusiness).all()]

    def test_502_then_success_refreshes(self):
        with patch.object(cron.requests, "post", side_effect=[
            response(502), response(200, {"elements": [LOCATION]}),
        ]) as post:
            cron.run()
        self.assertEqual(self.ids(), ["node/2"])
        self.assertEqual(post.call_count, 2)
        self.sleep.assert_called_once_with(5)

    def test_exhausted_retries_leave_existing_data(self):
        with patch.object(cron.requests, "post", side_effect=[
            requests.Timeout("timeout"), response(503), response(502),
        ]) as post:
            with self.assertRaises(requests.HTTPError):
                cron.run()
        self.assertEqual(post.call_count, 3)
        self.assertEqual(self.sleep.call_args_list, [call(5), call(20)])
        self.assertEqual(self.ids(), ["node/1"])

    def test_bad_request_is_not_retried(self):
        with patch.object(cron.requests, "post", return_value=response(400)) as post:
            with self.assertRaises(requests.HTTPError):
                cron.run()
        post.assert_called_once()
        self.sleep.assert_not_called()
        self.assertEqual(self.ids(), ["node/1"])

    def test_honors_retry_after(self):
        with patch.object(cron.requests, "post", side_effect=[
            response(429, retry_after="15"), response(200, {"elements": [LOCATION]}),
        ]):
            cron.run()
        self.sleep.assert_called_once_with(15)
        self.assertEqual(self.ids(), ["node/2"])

    def test_long_retry_after_stops_without_touching_data(self):
        with patch.object(cron.requests, "post", return_value=response(429, retry_after="120")) as post:
            with self.assertRaises(requests.HTTPError):
                cron.run()
        post.assert_called_once()
        self.sleep.assert_not_called()
        self.assertEqual(self.ids(), ["node/1"])

    def test_empty_or_partial_result_cannot_purge_map(self):
        for payload in (
            {"elements": []},
            {"remark": "query timed out", "elements": [LOCATION]},
            {"elements": [{"id": 3}]},
            {},
        ):
            with self.subTest(payload=payload):
                with patch.object(cron.requests, "post", return_value=response(200, payload)):
                    with self.assertRaises(ValueError):
                        cron.run()
                self.assertEqual(self.ids(), ["node/1"])
