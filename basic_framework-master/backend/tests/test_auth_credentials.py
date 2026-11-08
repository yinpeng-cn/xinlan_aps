"""Credential failures must remain client errors for both password entry points."""
import unittest
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.api.v1.module_system.auth import service
from app.core.exceptions import CustomException


class CredentialResponseTests(unittest.IsolatedAsyncioTestCase):
    async def check_login(self, entry, *, user_exists=True, password_valid=False):
        user = SimpleNamespace(password="hashed", status="0", tenant_id=1, id=1)
        crud = SimpleNamespace(
            get_by_username_crud=AsyncMock(return_value=user if user_exists else None),
            update_last_login_crud=AsyncMock(return_value=user),
        )
        request = SimpleNamespace(headers={})
        form = SimpleNamespace(username="test", password="wrong", login_type="password")
        with ExitStack() as stack:
            stack.enter_context(patch.object(service.settings, "CAPTCHA_ENABLE", False))
            stack.enter_context(patch.object(service, "AuthSchema", return_value=object()))
            stack.enter_context(patch.object(service, "UserCRUD", return_value=crud))
            stack.enter_context(patch.object(service, "ensure_login_allowed", new=AsyncMock()))
            failure = stack.enter_context(patch.object(service, "note_login_failure", new=AsyncMock(return_value="（计数提示）")))
            clear = stack.enter_context(patch.object(service, "clear_login_failures", new=AsyncMock()))
            verify = stack.enter_context(patch.object(service.PwdUtil, "verify_password", return_value=password_valid))
            token = stack.enter_context(patch.object(service.LoginService, "create_token_service", new=AsyncMock(return_value="token")))

            async def invoke():
                if entry == "standard":
                    return await service.LoginService.authenticate_user_service(request, None, form, None)
                return await service.LoginService.sso_login_service(request, None, None, "test", "wrong")

            if user_exists and password_valid:
                self.assertEqual(await invoke(), "token")
                failure.assert_not_awaited()
                clear.assert_awaited_once()
                token.assert_awaited_once()
            else:
                with self.assertRaises(CustomException) as caught:
                    await invoke()
                self.assertEqual(caught.exception.status_code, 401)
                self.assertEqual(caught.exception.code, 401)
                self.assertIn("计数提示", caught.exception.msg)
                failure.assert_awaited_once()
                clear.assert_not_awaited()
                token.assert_not_awaited()
                crud.update_last_login_crud.assert_not_awaited()
                if not user_exists:
                    verify.assert_not_called()

    async def test_wrong_password(self):
        for entry in ("standard", "sso"):
            with self.subTest(entry=entry):
                await self.check_login(entry)

    async def test_unknown_user(self):
        for entry in ("standard", "sso"):
            with self.subTest(entry=entry):
                await self.check_login(entry, user_exists=False)

    async def test_valid_password(self):
        for entry in ("standard", "sso"):
            with self.subTest(entry=entry):
                await self.check_login(entry, password_valid=True)


if __name__ == "__main__":
    unittest.main()
