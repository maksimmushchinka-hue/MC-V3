# -*- coding: utf-8 -*-
import unittest
from shop_db import DB, ShopError, parse_price


class ShopTests(unittest.TestCase):
    def setUp(self):
        self.db = DB()
        self.db.create_user("boss", "secret1", "owner")
        self.boss = self.db.login("boss", "secret1")
        self.db.add_user(self.boss, "alice", "alicepw1")
        self.db.add_user(self.boss, "bob", "bobpw123")
        self.alice = self.db.login("alice", "alicepw1")
        self.bob = self.db.login("bob", "bobpw123")

    def test_login(self):
        self.assertIsNone(self.db.login("boss", "wrong"))
        self.assertIsNone(self.db.login("nobody", "x"))
        self.assertEqual(self.db.login("BOSS", "secret1")["role"], "owner")

    def test_single_owner(self):
        with self.assertRaises(ShopError):
            self.db.create_user("boss2", "secret1", "owner")

    def test_user_cannot_add_users(self):
        with self.assertRaises(ShopError):
            self.db.add_user(self.alice, "eve", "evepw123")

    def test_users_only_own_services(self):
        sid = self.db.add_service(self.alice, "Сайт", "Лендинг", 5000)
        with self.assertRaises(ShopError):
            self.db.delete_service(self.bob, sid)
        with self.assertRaises(ShopError):
            self.db.update_service(self.bob, sid, "x", "", 1)
        self.db.update_service(self.alice, sid, "Сайт+", "", 6000)
        self.db.delete_service(self.alice, sid)
        self.assertEqual(len(self.db.list_services()), 0)

    def test_owner_manages_all(self):
        sid = self.db.add_service(self.alice, "Логотип", "", 100)
        self.db.update_service(self.boss, sid, "Логотип 2", "", 200)
        self.db.delete_service(self.boss, sid)

    def test_guest_denied(self):
        with self.assertRaises(ShopError):
            self.db.add_service(None, "x", "", 1)

    def test_forged_role_ignored(self):
        fake = dict(self.alice, role="owner")
        sid = self.db.add_service(self.bob, "A", "", 1)
        with self.assertRaises(ShopError):
            self.db.delete_service(fake, sid)

    def test_delete_user_cascades_and_owner_protected(self):
        self.db.add_service(self.alice, "A", "", 1)
        self.db.delete_user(self.boss, self.alice["id"])
        self.assertEqual(len(self.db.list_services()), 0)
        with self.assertRaises(ShopError):
            self.db.delete_user(self.boss, self.boss["id"])

    def test_password(self):
        self.db.set_password(self.alice, self.alice["id"], "newpass1")
        self.assertIsNotNone(self.db.login("alice", "newpass1"))
        with self.assertRaises(ShopError):
            self.db.set_password(self.alice, self.bob["id"], "hacked12")

    def test_search_and_filter(self):
        self.db.add_service(self.alice, "Дизайн 100%", "", 1)
        self.db.add_service(self.bob, "Видео", "монтаж", 2)
        self.assertEqual(len(self.db.list_services("100%")), 1)
        self.assertEqual(len(self.db.list_services("%")), 1)
        self.assertEqual(len(self.db.list_services(owner_id=self.bob["id"])), 1)

    def test_price(self):
        self.assertEqual(parse_price("1 500,5"), 1500.5)
        for bad in ("abc", "-1", "nan", "inf", "1e12"):
            with self.assertRaises(ShopError):
                parse_price(bad)


if __name__ == "__main__":
    unittest.main()
