"""
Test for the providers module.
"""

# Standard Library
import importlib
import sys
import types
import typing
from http import HTTPStatus
from unittest.mock import MagicMock, patch

# Third Party
import httpx2
from aiopenapi3 import ContentTypeError, RequestError

# Django
from django.conf import settings

# Django ESI
from esi import __url__ as esi_url
from esi import __version__ as esi_version
from esi.exceptions import HTTPClientError, HTTPNotModified
from esi.openapi_clients import ESIClientProvider
from esi.tests.test_openapi import SPEC_PATH

# Alliance Auth
from allianceauth.utils.testing import NoSocketsTestCase

# AA Sovereignty Timer
from sovtimer import (
    __app_name_verbose__,
    __esi_compatibility_date__,
    __github_url__,
    __version__,
)
from sovtimer.providers.esi import ESIHandler

MODULE = "sovtimer.providers"


class TestTypingTypeCheckingIfCondition(NoSocketsTestCase):
    """
    Test the `typing.TYPE_CHECKING` if condition.
    """

    def test_when_typing_TYPE_CHECKING_true_then_stub_types_are_imported_into_module_namespace(
        self,
    ):
        """
        Test that when `typing.TYPE_CHECKING` is set to `True`, the stub types from `esi.stubs` are imported into the module namespace.

        :return:
        :rtype:
        """

        fake_stubs = types.ModuleType("esi.stubs")
        fake_stubs.AllianceDetail = type("AllianceDetail", (), {})
        fake_stubs.SovereigntyCampaignsGetItem = type(
            "SovereigntyCampaignsGetItem", (), {}
        )

        original_sys_modules = sys.modules.copy()

        try:
            sys.modules["esi.stubs"] = fake_stubs

            with patch.object(typing, "TYPE_CHECKING", True):
                providers = importlib.import_module(MODULE + ".esi")
                importlib.reload(providers)

                self.assertTrue(hasattr(providers, "AllianceDetail"))
                self.assertTrue(hasattr(providers, "SovereigntyCampaignsGetItem"))
        finally:
            sys.modules.clear()
            sys.modules.update(original_sys_modules)

            try:
                importlib.reload(importlib.import_module(MODULE + ".esi"))
            except Exception:
                pass


class TestESIHandlerResult(NoSocketsTestCase):
    """
    Test the ESIHandler.result method.
    """

    def test_returns_result_when_operation_succeeds(self):
        """
        Test returning an ESIHandler result.

        :return:
        :rtype:
        """

        operation = MagicMock()
        operation.operation = MagicMock(operationId="GetSomething")
        operation.result.return_value = {"data": 1}

        result = ESIHandler.result(
            operation=operation,
            use_etag=True,
            return_response=False,
            force_refresh=False,
            use_cache=True,
        )

        self.assertEqual(result, {"data": 1})
        operation.result.assert_called_once_with(
            use_etag=True, return_response=False, force_refresh=False, use_cache=True
        )

    def test_returns_result_and_response_when_return_response_true(self):
        """
        Test returning an ESIHandler result along with the response when `return_response` is set to `True`.

        :return:
        :rtype:
        """

        operation = MagicMock()
        operation.operation = MagicMock(operationId="GetSomething")
        response_obj = MagicMock()
        operation.result.return_value = ([1, 2, 3], response_obj)

        result = ESIHandler.result(
            operation=operation,
            use_etag=False,
            return_response=True,
            force_refresh=True,
            use_cache=False,
        )

        self.assertIsInstance(result, tuple)
        self.assertEqual(result[0], [1, 2, 3])
        self.assertIs(result[1], response_obj)
        operation.result.assert_called_once_with(
            use_etag=False, return_response=True, force_refresh=True, use_cache=False
        )

    def test_returns_none_on_http_not_modified(self):
        """
        Test returns `None` on HTTP Not Modified.

        :return:
        :rtype:
        """

        operation = MagicMock()
        operation.operation = MagicMock(operationId="GetSomething")
        # HTTPNotModified requires status_code and headers
        operation.result.side_effect = HTTPNotModified(304, {})

        result = ESIHandler.result(operation=operation, return_response=False)

        self.assertIsNone(result)

    def test_returns_none_tuple_on_http_not_modified_when_return_response_true(self):
        """
        Test returns `None` on HTTP Not Modified when `return_response` is set to `True`.

        :return:
        :rtype:
        """

        operation = MagicMock()
        operation.operation = MagicMock(operationId="GetSomething")
        # HTTPNotModified requires status_code and headers
        operation.result.side_effect = HTTPNotModified(304, {})

        result = ESIHandler.result(operation=operation, return_response=True)

        self.assertEqual(result, (None, None))

    def test_returns_none_on_content_type_error(self):
        """
        Test returns `None` on content type error.

        :return:
        :rtype:
        """

        operation = MagicMock()
        operation.operation = MagicMock(operationId="GetSomething")
        # ContentTypeError requires operation, content_type, message and response
        operation.result.side_effect = ContentTypeError(
            None, "application/json", "invalid", None
        )

        result = ESIHandler.result(operation=operation)

        self.assertIsNone(result)

    def test_returns_none_on_client_or_request_error(self):
        """
        Test returns `None` on client or request error.

        :return:
        :rtype:
        """

        # HTTPClientError requires status_code, headers and data; construct with dummy values
        client_exc = HTTPClientError(HTTPStatus.INTERNAL_SERVER_ERROR, {}, None)
        # RequestError requires operation, request, data and parameters
        request_exc = RequestError(None, None, None, None)

        for exc in (client_exc, request_exc):
            operation = MagicMock()
            operation.operation = MagicMock(operationId="GetSomething")
            operation.result.side_effect = exc

            result = ESIHandler.result(operation=operation)
            self.assertIsNone(result)

    def test_returns_none_on_esi_error_limit_exception(self):
        """
        Test returns `None` when an ESI error limit exception is raised.

        :return:
        :rtype:
        """

        fake_error_limit_exception = type("FakeErrorLimitException", (Exception,), {})
        operation = MagicMock()
        operation.operation = MagicMock(operationId="GetSomething")
        operation.result.side_effect = fake_error_limit_exception("error limit hit")

        with (
            patch(
                MODULE + ".esi.ESIErrorLimitException",
                fake_error_limit_exception,
            ),
            patch(MODULE + ".esi.logger.warning") as mock_warning,
        ):
            result = ESIHandler.result(operation=operation)

        self.assertIsNone(result)
        mock_warning.assert_called_once()
        self.assertIn(
            "ESI rate limit hit, request not sent",
            mock_warning.call_args.kwargs["msg"],
        )

    def test_returns_none_on_esi_bucket_limit_exception(self):
        """
        Test returns `None` when an ESI bucket limit exception is raised.

        :return:
        :rtype:
        """

        fake_bucket_limit_exception = type("FakeBucketLimitException", (Exception,), {})
        operation = MagicMock()
        operation.operation = MagicMock(operationId="GetSomething")
        operation.result.side_effect = fake_bucket_limit_exception("bucket limit hit")

        with (
            patch(
                MODULE + ".esi.ESIBucketLimitException",
                fake_bucket_limit_exception,
            ),
            patch(MODULE + ".esi.logger.warning") as mock_warning,
        ):
            result = ESIHandler.result(operation=operation)

        self.assertIsNone(result)
        mock_warning.assert_called_once()
        self.assertIn(
            "ESI rate limit hit, request not sent",
            mock_warning.call_args.kwargs["msg"],
        )

    def test_returns_none_tuple_on_esi_bucket_limit_when_return_response_true(self):
        """
        Test returns `(None, None)` when a bucket limit exception is raised and `return_response` is true.

        :return:
        :rtype:
        """

        fake_bucket_limit_exception = type("FakeBucketLimitException", (Exception,), {})
        operation = MagicMock()
        operation.operation = MagicMock(operationId="GetSomething")
        operation.result.side_effect = fake_bucket_limit_exception("bucket limit hit")

        with patch(
            MODULE + ".esi.ESIBucketLimitException",
            fake_bucket_limit_exception,
        ):
            result = ESIHandler.result(operation=operation, return_response=True)

        self.assertEqual(result, (None, None))

    def test_passes_extra_kwargs_to_operation_result(self):
        """
        Test passes extra kwargs to operation result.

        :return:
        :rtype:
        """

        operation = MagicMock()
        operation.operation = MagicMock(operationId="GetSomething")
        operation.result.return_value = "ok"

        result = ESIHandler.result(
            operation=operation,
            use_etag=False,
            return_response=False,
            force_refresh=True,
            use_cache=False,
            foo="bar",
        )

        self.assertEqual(result, "ok")
        operation.result.assert_called_once_with(
            use_etag=False,
            return_response=False,
            force_refresh=True,
            use_cache=False,
            foo="bar",
        )


class TestESIHandlerGetSovereigntyCampaigns(NoSocketsTestCase):
    """
    Test the ESIHandler.get_sovereignty_campaigns method.
    """

    def test_returns_campaigns_when_esi_returns_data(self):
        """
        Test that the method returns sovereignty campaigns when ESI returns data.

        :return:
        :rtype:
        """

        with (
            patch(MODULE + ".esi.esi", new=MagicMock()),
            patch(MODULE + ".esi.ESIHandler.result") as mock_result,
        ):
            mock_result.return_value = [{"campaign_id": 1}, {"campaign_id": 2}]

            result = ESIHandler.get_sovereignty_campaigns()

            self.assertEqual(len(result), 2)
            mock_result.assert_called_once()

            _, called_kwargs = mock_result.call_args

            self.assertIn("operation", called_kwargs)
            self.assertFalse(called_kwargs.get("force_refresh"))

    def test_raises_exception_when_result_raises(self):
        """
        Test that an exception is raised when the ESIHandler.result method raises an exception.

        :return:
        :rtype:
        """

        with (
            patch(MODULE + ".esi.esi", new=MagicMock()),
            patch(
                MODULE + ".esi.ESIHandler.result",
                side_effect=Exception("Error"),
            ) as mock_result,
        ):
            with self.assertRaises(Exception):
                ESIHandler.get_sovereignty_campaigns()

            mock_result.assert_called_once()

            _, called_kwargs = mock_result.call_args

            self.assertIn("operation", called_kwargs)
            self.assertFalse(called_kwargs.get("force_refresh"))

    def test_logs_debug_message_when_fetching_campaigns(self):
        """
        Test that a debug message is logged when fetching sovereignty campaigns from ESI.

        :return:
        :rtype:
        """

        with (
            patch(MODULE + ".esi.esi", new=MagicMock()),
            patch(MODULE + ".esi.logger.debug") as mock_logger,
            patch(MODULE + ".esi.ESIHandler.result") as mock_result,
        ):
            mock_result.return_value = [{"campaign_id": 1}]

            ESIHandler.get_sovereignty_campaigns()

            mock_logger.assert_any_call("Fetching sovereignty campaigns from ESI…")


class TestESIHandlerGetAlliancesAllianceId(NoSocketsTestCase):
    """
    Test the ESIHandler.get_alliances_alliance_id method.
    """

    @patch(MODULE + ".esi.esi", new=MagicMock())
    @patch(MODULE + ".esi.ESIHandler.result")
    def test_returns_alliance_data_when_operation_succeeds(self, mock_result):
        """
        Test that the method returns alliance data when the ESI operation succeeds.

        :param mock_result:
        :type mock_result:
        :return:
        :rtype:
        """

        mock_response = {"alliance_id": 12345, "name": "Test Alliance"}
        mock_result.return_value = mock_response

        result = ESIHandler.get_alliances_alliance_id(alliance_id=12345)

        self.assertEqual(result, mock_response)
        mock_result.assert_called_once()
        _, called_kwargs = mock_result.call_args
        self.assertIn("operation", called_kwargs)
        self.assertFalse(called_kwargs.get("force_refresh"))

    @patch(MODULE + ".esi.esi", new=MagicMock())
    @patch(MODULE + ".esi.ESIHandler.result")
    def test_passes_force_refresh_to_result_operation(self, mock_result):
        """
        Test that the force_refresh parameter is passed correctly to the ESIHandler.result method.

        :param mock_result:
        :type mock_result:
        :return:
        :rtype:
        """

        mock_response = {"alliance_id": 12345, "name": "Test Alliance"}
        mock_result.return_value = mock_response

        result = ESIHandler.get_alliances_alliance_id(
            alliance_id=12345, force_refresh=True
        )

        self.assertEqual(result, mock_response)
        mock_result.assert_called_once()
        _, called_kwargs = mock_result.call_args
        self.assertIn("operation", called_kwargs)
        self.assertTrue(called_kwargs.get("force_refresh"))


class TestESIHandlerGetSovereigntySystems(NoSocketsTestCase):
    """
    Test the ESIHandler.get_sovereignty_systems method.
    """

    def test_returns_systems_when_esi_returns_data(self):
        """
        Test that the ESIHandler.get_sovereignty_systems method returns a list of systems.

        :return:
        :rtype:
        """

        with (
            patch(MODULE + ".esi.esi", new=MagicMock()),
            patch(MODULE + ".esi.ESIHandler.result") as mock_result,
        ):
            mock_result.return_value = [{"system_id": 1}, {"system_id": 2}]

            result = ESIHandler.get_sovereignty_systems()

            self.assertEqual(len(result), 2)
            mock_result.assert_called_once()

            _, called_kwargs = mock_result.call_args

            self.assertIn("operation", called_kwargs)
            self.assertFalse(called_kwargs.get("force_refresh"))

    def test_raises_exception_when_result_raises(self):
        """
        Test that an exception is raised when the ESIHandler.result method raises an exception.

        :return:
        :rtype:
        """

        with (
            patch(MODULE + ".esi.esi", new=MagicMock()),
            patch(
                MODULE + ".esi.ESIHandler.result",
                side_effect=Exception("Error"),
            ) as mock_result,
        ):
            with self.assertRaises(Exception):
                ESIHandler.get_sovereignty_systems()

            mock_result.assert_called_once()
            _, called_kwargs = mock_result.call_args
            self.assertIn("operation", called_kwargs)
            self.assertFalse(called_kwargs.get("force_refresh"))

    def test_logs_debug_message_when_fetching_systems(self):
        """
        Test that the AppLogger provider correctly logs system information.

        :return:
        :rtype:
        """

        with (
            patch(MODULE + ".esi.esi", new=MagicMock()),
            patch(MODULE + ".esi.logger.debug") as mock_logger,
            patch(MODULE + ".esi.ESIHandler.result") as mock_result,
        ):
            mock_result.return_value = [{"system_id": 1}]

            ESIHandler.get_sovereignty_systems()

            mock_logger.assert_any_call("Fetching sovereignty systems from ESI…")


class TestUserAgent(NoSocketsTestCase):
    """
    Test suite for verifying the `User-Agent` header in ESI requests.
    """

    @patch.object(httpx2.Client, "send")
    def test_user_agent_header(self, send: MagicMock):
        """
        Test that the `User-Agent` header is correctly set in ESI requests.

        This test verifies that the `User-Agent` header in HTTP requests made by the ESI client
        is constructed correctly based on the provided application name, version, and other metadata.

        Args:
            send (MagicMock): A mocked `httpx2.Client.send` method to intercept HTTP requests and provide a controlled response.

        Assertions:
            - The `User-Agent` header in the HTTP request matches the expected format.
            - The `players` field in the response JSON is correctly parsed and matches the expected value.
        """

        # Initialize the ESI client provider with test-specific metadata
        esi = ESIClientProvider(
            ua_appname=__app_name_verbose__,  # Application name for the User-Agent header
            ua_url=__github_url__,  # Application URL for the User-Agent header
            ua_version=__version__,  # Application version for the User-Agent header
            compatibility_date=__esi_compatibility_date__,  # Compatibility date for the ESI spec
            spec_file=SPEC_PATH,  # Path to the OpenAPI specification file
            operations=["GetStatus"],  # Operations to include in the ESI client
        )

        # Mock the HTTP response returned by the `send` method
        send.return_value = httpx2.Response(
            status_code=HTTPStatus.OK,  # HTTP status code for the response
            json={  # Mocked JSON response body
                "players": 1234,
                "server_version": "1234",
                "start_time": "2029-09-19T11:02:08Z",
            },
            request=httpx2.Request(method="GET", url="test"),  # Mocked HTTP request
        )

        # Perform the ESI client request and retrieve the status
        status = esi.client.Status.GetStatus().result()

        # Retrieve the arguments passed to the mocked `send` method
        call_args, call_kwargs = send.call_args

        # Assert that the `User-Agent` header matches the expected format
        self.assertEqual(
            first=call_args[0].headers["user-agent"],
            second=(
                f"AaSovereigntyTimer/{__version__} "
                f"({settings.ESI_USER_CONTACT_EMAIL}; +{__github_url__}) "
                f"DjangoEsi/{esi_version} (+{esi_url})"
            ),
        )

        # Assert that the `players` field in the response matches the expected value
        self.assertEqual(first=status.players, second=1234)
