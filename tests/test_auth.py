import sys
import unittest
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.api.routes.auth import list_users, login, logout, logout_all, refresh_tokens, register
from app.core.rate_limit import SlidingWindowRateLimiter
from app.core.security import decode_access_token, decode_refresh_token, hash_password, require_roles
from app.db.base import Base
from app.models.refresh_token import RefreshToken  # noqa: F401
from app.models.user import User  # noqa: F401
from app.schemas.auth import LogoutRequest, RefreshTokenRequest, UserLogin, UserRegister


class AuthAndRoleTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:", future=True)
        Base.metadata.create_all(bind=self.engine)
        Session = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)
        self.db = Session()
        self.admin = User(
            full_name="Admin User",
            email="admin@medistore.in",
            password_hash=hash_password("admin123"),
            role="admin",
        )
        self.db.add(self.admin)
        self.db.commit()
        self.db.refresh(self.admin)

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_register_login_and_role_guard(self):
        created = register(
            UserRegister(
                full_name="Rohan Verma",
                email="Rohan@MediStore.in",
                password="secret123",
                role="pharmacist",
            ),
            db=self.db,
        )
        self.assertEqual(created.email, "rohan@medistore.in")
        self.assertEqual(created.role, "pharmacist")

        users = list_users(db=self.db)
        self.assertGreaterEqual(len(users), 2)

        # Duplicate email fails with 409
        with self.assertRaises(HTTPException) as dup_ctx:
            register(
                UserRegister(
                    full_name="Duplicate",
                    email="rohan@medistore.in",
                    password="secret123",
                    role="cashier",
                ),
                db=self.db,
            )
        self.assertEqual(dup_ctx.exception.status_code, 409)

        # Login succeeds and issues access token with role
        logged = login(
            UserLogin(email="rohan@medistore.in", password="secret123"),
            db=self.db,
        )
        self.assertEqual(logged.user.full_name, "Rohan Verma")
        decoded = decode_access_token(logged.access_token)
        self.assertEqual(decoded["role"], "pharmacist")

        # Wrong password fails with 401
        with self.assertRaises(HTTPException) as bad_ctx:
            login(
                UserLogin(email="rohan@medistore.in", password="wrongpass"),
                db=self.db,
            )
        self.assertEqual(bad_ctx.exception.status_code, 401)

        # Role guard rejects pharmacist on admin-only dependency
        admin_only = require_roles("admin")
        with self.assertRaises(HTTPException) as role_ctx:
            admin_only(current_user=logged.user)
        self.assertEqual(role_ctx.exception.status_code, 403)

    def test_refresh_token_rotation_reuse_detection_and_logout(self):
        register(
            UserRegister(
                full_name="Ananya Rao",
                email="ananya@medistore.in",
                password="secret123",
                role="admin",
            ),
            db=self.db,
        )
        reg = login(
            UserLogin(email="ananya@medistore.in", password="secret123"),
            db=self.db,
        )
        self.assertTrue(reg.refresh_token)
        self.assertEqual(decode_refresh_token(reg.refresh_token)["type"], "refresh")

        # Refresh token cannot be used as an access token, and vice versa
        with self.assertRaises(HTTPException) as type_ctx:
            decode_access_token(reg.refresh_token)
        self.assertEqual(type_ctx.exception.status_code, 401)

        with self.assertRaises(HTTPException) as rev_type_ctx:
            decode_refresh_token(reg.access_token)
        self.assertEqual(rev_type_ctx.exception.status_code, 401)

        # Refresh rotates token pair
        refreshed = refresh_tokens(
            RefreshTokenRequest(refresh_token=reg.refresh_token),
            db=self.db,
        )
        self.assertNotEqual(refreshed.refresh_token, reg.refresh_token)
        self.assertEqual(refreshed.user.email, "ananya@medistore.in")

        # Reusing the old refresh token fails and revokes all active sessions
        with self.assertRaises(HTTPException) as reuse_ctx:
            refresh_tokens(
                RefreshTokenRequest(refresh_token=reg.refresh_token),
                db=self.db,
            )
        self.assertEqual(reuse_ctx.exception.status_code, 401)

        # The rotated token is now also revoked due to reuse detection
        with self.assertRaises(HTTPException) as revoked_ctx:
            refresh_tokens(
                RefreshTokenRequest(refresh_token=refreshed.refresh_token),
                db=self.db,
            )
        self.assertEqual(revoked_ctx.exception.status_code, 401)

        # Login again and test logout + logout_all
        session_one = login(
            UserLogin(email="ananya@medistore.in", password="secret123"),
            db=self.db,
        )
        session_two = login(
            UserLogin(email="ananya@medistore.in", password="secret123"),
            db=self.db,
        )

        logout(LogoutRequest(refresh_token=session_one.refresh_token), db=self.db)
        with self.assertRaises(HTTPException) as logout_ctx:
            refresh_tokens(
                RefreshTokenRequest(refresh_token=session_one.refresh_token),
                db=self.db,
            )
        self.assertEqual(logout_ctx.exception.status_code, 401)

        user = self.db.get(User, session_two.user.id)
        logout_all(current_user=user, db=self.db)
        with self.assertRaises(HTTPException) as logout_all_ctx:
            refresh_tokens(
                RefreshTokenRequest(refresh_token=session_two.refresh_token),
                db=self.db,
            )
        self.assertEqual(logout_all_ctx.exception.status_code, 401)

    def test_auth_rate_limiter_blocks_excessive_attempts(self):
        limiter = SlidingWindowRateLimiter(max_requests=3, window_seconds=60)
        limiter.check("login:127.0.0.1")
        limiter.check("login:127.0.0.1")
        limiter.check("login:127.0.0.1")
        with self.assertRaises(HTTPException) as rate_ctx:
            limiter.check("login:127.0.0.1")
        self.assertEqual(rate_ctx.exception.status_code, 429)


if __name__ == "__main__":
    unittest.main()
