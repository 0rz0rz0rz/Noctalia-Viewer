"""Saving, metadata, trash and folder lists, on generated pictures only."""

import io
import os
import struct
import unittest
from unittest import mock

import sandbox
from sandbox import Image, corners, exif, folder, picture

import folder as folders
import metadata
import save
import trash
from save import Edit
from PySide6.QtGui import QColorSpace, QImage

UPRIGHT = ["red", "green", "blue", "yellow"]
TURNED = {1: ["blue", "red", "yellow", "green"], 2: ["yellow", "blue", "green", "red"], 3: ["green", "yellow", "red", "blue"]}
ICC = bytes(QColorSpace(QColorSpace.NamedColorSpace.DisplayP3).iccProfile().data())


def scan(data):
    """The compressed picture data of a JPEG."""
    return data[metadata.jpeg_segments(data)[-1][1]:]


def oriented(orientation):
    """The stored pixels that look like picture() once `orientation` is applied."""
    T = Image.Transpose
    undo = {1: None, 2: T.FLIP_LEFT_RIGHT, 3: T.ROTATE_180, 4: T.FLIP_TOP_BOTTOM, 5: T.TRANSPOSE, 6: T.ROTATE_90,
            7: T.TRANSVERSE, 8: T.ROTATE_270}[orientation]
    image = picture()
    return image.transpose(undo) if undo is not None else image


class Files(unittest.TestCase):
    def setUp(self):
        self.dir = folder(self.id().split(".")[-1])

    def make(self, name, image=None, **options):
        path = self.dir / name
        (image or picture()).save(path, **options)
        return str(path)

    def replace(self, path, edit):
        saved = save.replace(path, edit, save.stamp(path))
        self.assertEqual([n for n in os.listdir(self.dir) if n.endswith(".tmp")], [])
        return saved

    def stored(self, path):
        with Image.open(path) as image:
            image.load()
            return image

    def look(self, path):
        return save.decode(save.read_bytes(path))


class JpegTests(Files):
    def test_every_orientation_shows_upright_and_turns_without_touching_the_picture(self):
        for orientation in range(1, 9):
            for turns in (1, 2, 3):
                path = self.make("a.jpg", oriented(orientation), exif=exif(orientation), quality=95, icc_profile=ICC)
                before = save.read_bytes(path)
                self.assertEqual(corners(self.look(path)), UPRIGHT, orientation)
                saved = self.replace(path, Edit(turns))
                after = save.read_bytes(path)
                self.assertEqual(corners(self.look(path)), TURNED[turns], (orientation, turns))
                self.assertEqual(scan(after), scan(before))
                self.assertEqual(len(after), len(before))
                self.assertIsNone(saved.backup)
                self.assertIn(b"MAKERNOTE-stays-as-it-is", after)
                self.assertEqual(self.stored(path).info["icc_profile"], ICC)

    def test_turning_a_jpeg_without_metadata(self):
        path = self.make("a.jpg", quality=95)
        before = save.read_bytes(path)
        self.replace(path, Edit(1))
        self.assertEqual(corners(self.look(path)), TURNED[1])
        self.assertEqual(scan(save.read_bytes(path)), scan(before))
        self.assertEqual(self.stored(path).getexif()[0x0112], 6)

    def test_metadata_without_an_orientation_gets_one_and_keeps_the_rest(self):
        path = self.make("a.jpg", exif=exif(), quality=95)
        self.replace(path, Edit(3))
        self.assertEqual(corners(self.look(path)), TURNED[3])
        blob = metadata.find_exif(save.read_bytes(path))
        self.assertEqual(metadata.camera_details(blob)["taken"], (2024, 5, 6, 7, 8, 9))
        self.assertEqual(metadata.camera_details(blob)["camera"], "Test Camera")
        self.assertIn(b"MAKERNOTE-stays-as-it-is", blob)

    def test_four_turns_are_the_original_again(self):
        path = self.make("a.jpg", exif=exif(1), quality=95)
        before = save.read_bytes(path)
        for _ in range(4):
            self.replace(path, Edit(1))
        self.assertEqual(save.read_bytes(path), before)

    def test_a_crop_keeps_metadata_and_puts_the_original_into_the_trash(self):
        path = self.make("a.jpg", oriented(6), exif=exif(6), quality=90, icc_profile=ICC, comment=b"hello")
        before = save.read_bytes(path)
        self.assertEqual(save.plan(before, Edit(0, (120, 0, 120, 80))), save.Plan(save.LOSSY, "jpeg", "loss.recompress"))
        saved = self.replace(path, Edit(1, (120, 0, 100, 80)))  # the green quarter
        image, stored = self.look(path), self.stored(path)
        self.assertEqual((image.width(), image.height()), (80, 100))
        self.assertEqual(set(corners(image)), {"green"})
        self.assertEqual(stored.info["icc_profile"], ICC)
        self.assertEqual(stored.info["comment"], b"hello")
        self.assertEqual(stored.getexif()[0x0112], 1)
        sub = stored.getexif().get_ifd(0x8769)
        self.assertEqual((sub[0x9003], sub[0xA002], sub[0xA003]), ("2024:05:06 07:08:09", 80, 100))
        self.assertEqual(sub[0x927C], b"MAKERNOTE-stays-as-it-is")
        self.assertEqual(save.read_bytes(saved.backup.file), before)
        save.undo_replace(saved)
        self.assertEqual(save.read_bytes(path), before)
        self.assertFalse(os.path.exists(saved.backup.info))

    def test_a_crop_removes_the_small_preview_that_shows_the_whole_picture(self):
        small = io.BytesIO()
        picture(60, 40).save(small, "JPEG")
        small = small.getvalue()
        # IFD0 with the orientation, then IFD1 with the preview
        blob = struct.pack("<2sHI", b"II", 42, 8) + struct.pack("<HHHIHHI", 1, 0x112, 3, 1, 1, 0, 26)
        blob += struct.pack("<HHHIIHHIII", 2, 0x201, 4, 1, 56, 0x202, 4, 1, len(small), 0) + small
        path = self.make("a.jpg", exif=b"Exif\0\0" + blob, quality=90)
        self.assertIn(small, save.read_bytes(path))
        self.replace(path, Edit(1))
        self.assertIn(small, save.read_bytes(path))
        self.replace(path, Edit(0, (0, 0, 50, 50)))
        self.assertNotIn(small[100:200], save.read_bytes(path))
        self.assertEqual(set(corners(self.look(path))), {"blue"})

    def test_xmp_orientation_follows(self):
        xmp = b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:Description tiff:Orientation="1" xmp:Rating="5"/></x:xmpmeta>'
        path = self.make("a.jpg", exif=exif(1), xmp=xmp)
        self.replace(path, Edit(1))
        self.assertIn(b'tiff:Orientation="6" xmp:Rating="5"', save.read_bytes(path))
        self.replace(path, Edit(0, (0, 0, 50, 50)))
        self.assertIn(b'tiff:Orientation="1" xmp:Rating="5"', save.read_bytes(path))

    def test_cmyk_can_turn_but_not_be_cropped_in_place(self):
        path = self.make("a.jpg", picture(mode="CMYK"), quality=95)
        self.replace(path, Edit(1))
        self.assertEqual(save.plan(save.read_bytes(path), Edit(0, (0, 0, 9, 9))).kind, save.COPY_ONLY)
        copy = save.save_copy(path, Edit(0, (0, 0, 90, 90)))
        self.assertTrue(copy.path.endswith("a-edited.png"))

    def test_hdr_and_motion_extras_are_announced(self):
        path = self.make("a.jpg")
        data = save.read_bytes(path)
        data = data[:2] + metadata.jpeg_segment(0xE2, b"MPF\0" + bytes(20)) + data[2:] + b"SECOND PICTURE"
        self.assertEqual(save.plan(data, Edit(1)).kind, save.LOSSLESS)
        self.assertTrue(metadata.rotate_jpeg(data, 1).endswith(b"SECOND PICTURE"))
        self.assertEqual(save.plan(data, Edit(0, (0, 0, 9, 9))).reason, "loss.extras")


class OtherFormatTests(Files):
    def test_png_stays_exact_with_all_its_chunks(self):
        from PIL.PngImagePlugin import PngInfo
        for mode in ("RGB", "RGBA", "L", "LA", "P", "1"):
            info = PngInfo()
            info.add_text("Title", "kept")
            path = self.make("a.png", picture(mode=mode), pnginfo=info, icc_profile=None if mode in "L1LA" else ICC, dpi=(300, 300),
                             exif=exif())
            before = self.look(path)
            self.replace(path, Edit(1, (20, 10, 101, 77)))
            stored = self.stored(path)
            self.assertEqual((stored.size, stored.mode), ((77, 101), mode))
            self.assertEqual(stored.text["Title"], "kept")
            self.assertAlmostEqual(stored.info["dpi"][0], 300, 0)
            self.assertEqual(self.look(path).convertToFormat(QImage.Format.Format_ARGB32),
                             Edit(1, (20, 10, 101, 77)).apply(before).convertToFormat(QImage.Format.Format_ARGB32))

    def test_png_with_transparent_color_and_16_bit(self):
        path = self.make("t.png", transparency=(220, 30, 30))
        self.replace(path, Edit(2))
        self.assertEqual(self.look(path).pixelColor(200, 130).alpha(), 0)
        deep = QImage(64, 32, QImage.Format.Format_RGBX64)
        for y in range(32):
            for x in range(64):
                deep.setPixel(x, y, 0xFF000000 | x * 4 << 16 | y * 8 << 8)
        path = str(self.dir / "deep.png")
        self.assertTrue(deep.save(path))
        self.replace(path, Edit(1))
        self.assertEqual(metadata.png_chunks(save.read_bytes(path))[0][1][8], 16)
        self.assertEqual(self.look(path).size().toTuple(), (32, 64))

    def test_png_and_webp_orientation(self):
        for name, options in (("a.png", {}), ("a.webp", {"lossless": True})):
            for orientation in range(1, 9):
                path = self.make(name, oriented(orientation), exif=exif(orientation), **options)
                self.assertEqual(corners(self.look(path)), UPRIGHT, (name, orientation))
                self.replace(path, Edit(1))
                self.assertEqual(corners(self.look(path)), TURNED[1], (name, orientation))

    def test_webp(self):
        path = self.make("a.webp", lossless=True, exif=exif(1), icc_profile=ICC)
        self.assertIsNone(self.replace(path, Edit(1)).backup)
        self.assertEqual(self.stored(path).info["icc_profile"], ICC)
        self.assertEqual(metadata.camera_details(metadata.find_exif(save.read_bytes(path)))["camera"], "Test Camera")
        path = self.make("b.webp", quality=80)
        self.assertEqual(save.plan(save.read_bytes(path), Edit(1)).reason, "loss.recompress")
        self.assertIsNotNone(self.replace(path, Edit(1)).backup)
        self.assertEqual(corners(self.look(path)), TURNED[1])

    def test_tiff_and_bmp(self):
        for tiffinfo in ({}, {0x0112: 6}):
            path = self.make("a.tif", oriented(tiffinfo.get(0x0112, 1)), tiffinfo=tiffinfo, compression="tiff_lzw")
            self.replace(path, Edit(1))
            self.assertEqual(corners(self.look(path)), TURNED[1])
        self.assertEqual(save.plan(save.read_bytes(path), Edit(0, (0, 0, 9, 9))).kind, save.COPY_ONLY)
        path = self.make("a.bmp")
        self.replace(path, Edit(3, (0, 0, 120, 160)))
        self.assertEqual(self.look(path).size().toTuple(), (160, 120))

    def test_files_with_several_pictures_are_never_replaced(self):
        frames = [picture(), picture().rotate(180)]
        for name in ("a.gif", "a.webp", "a.png", "a.tif"):
            path = self.make(name, frames[0], save_all=True, append_images=frames[1:])
            before = save.read_bytes(path)
            with self.assertRaises(save.SaveError):
                save.replace(path, Edit(1), save.stamp(path))
            self.assertEqual(save.read_bytes(path), before)
            self.assertEqual(corners(self.look(save.save_copy(path, Edit(1)).path)), TURNED[1])


class SafetyTests(Files):
    def test_a_copy_never_takes_an_existing_name(self):
        path = self.make("a.jpg", quality=95)
        first, second = save.save_copy(path, Edit(1)), save.save_copy(path, Edit(2))
        self.assertEqual([os.path.basename(s.path) for s in (first, second)], ["a-edited.jpg", "a-edited-2.jpg"])
        self.assertEqual(corners(self.look(first.path)), TURNED[1])
        self.assertEqual(corners(self.look(path)), UPRIGHT)

    def test_a_file_that_changed_meanwhile_is_not_overwritten(self):
        path = self.make("a.jpg")
        seen = save.stamp(path)
        self.make("a.jpg", picture(300, 200))
        before = save.read_bytes(path)
        with self.assertRaises(save.SaveError) as caught:
            save.replace(path, Edit(1), seen)
        self.assertEqual(caught.exception.key, "save.changed")
        self.assertEqual(save.read_bytes(path), before)

    def test_every_failure_leaves_the_original_and_no_leftovers(self):
        path = self.make("a.jpg", exif=exif(1))
        before = save.read_bytes(path)
        targets = ("save.os.replace", "save.os.fsync", "save._check", "save.encode", "save.trash.keep", "save.shutil.copymode")
        for target in targets:
            with mock.patch(target, side_effect=OSError(28, "No space left on device")), self.assertRaises(save.SaveError):
                save.replace(path, Edit(1, (0, 0, 100, 100)), save.stamp(path))
            self.assertEqual(save.read_bytes(path), before, target)
            self.assertEqual(os.listdir(self.dir), ["a.jpg"], target)
        trashed = sandbox.HOME / "data" / "Trash" / "files"
        self.assertFalse([n for n in os.listdir(trashed) if (trashed / n).read_bytes() == before] if trashed.exists() else [])

    def test_a_wrong_result_is_noticed(self):
        path = self.make("a.jpg", quality=95)
        before = save.read_bytes(path)
        for edit, wrong in ((Edit(1), before), (Edit(0, (0, 0, 120, 80)), save.encode(before, Edit(0, (120, 80, 120, 80)), save.plan(before, Edit(0, (1, 1, 2, 2)))))):
            with mock.patch("save.encode", return_value=wrong), self.assertRaises(save.SaveError) as caught:
                save.replace(path, edit, save.stamp(path))
            self.assertEqual(caught.exception.key, "save.check")
        self.assertEqual(save.read_bytes(path), before)

    def test_read_only_files_links_and_modes(self):
        path = self.make("a.jpg")
        os.chmod(path, 0o444)
        with self.assertRaises(save.SaveError) as caught:
            save.replace(path, Edit(1), save.stamp(path))
        self.assertEqual(caught.exception.key, "save.permission")
        os.chmod(path, 0o640)
        link = str(self.dir / "link.jpg")
        os.symlink(path, link)
        self.replace(link, Edit(1))
        self.assertTrue(os.path.islink(link))
        self.assertEqual(corners(self.look(path)), TURNED[1])
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o640)

    def test_damaged_files_can_not_be_replaced(self):
        path = self.make("a.jpg", exif=exif(1), quality=95)
        data = save.read_bytes(path)
        for broken in (data[:len(data) // 2], data[:30], b"\xff\xd8\xff\xe1\x00", data.replace(b"MM\0*", b"MM\0*\xff\xff\xff\xff"[:4], 1)[:-900]):
            with open(path, "wb") as out:
                out.write(broken)
            with self.assertRaises(save.SaveError):
                save.replace(path, Edit(1, (0, 0, 50, 50)), save.stamp(path))
            self.assertEqual(save.read_bytes(path), broken)


class TrashTests(Files):
    def test_move_and_restore(self):
        path = self.make("Größe 100% [1].jpg")
        before = save.read_bytes(path)
        item = trash.move(path)
        self.assertFalse(os.path.exists(path))
        self.assertTrue(item.file.startswith(str(sandbox.HOME / "data" / "Trash")))
        info = save.read_bytes(item.info).decode()
        self.assertIn("Gr%C3%B6%C3%9Fe%20100%25%20%5B1%5D.jpg", info)
        self.assertRegex(info, r"DeletionDate=\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\n")
        trash.restore(item)
        self.assertEqual(save.read_bytes(path), before)
        self.assertFalse(os.path.exists(item.info))

    def test_same_names_and_a_taken_place(self):
        path = self.make("a.jpg")
        first = trash.move(path)
        self.make("a.jpg", picture(10, 10))
        second = trash.move(path)
        self.assertNotEqual(first.file, second.file)
        self.make("a.jpg", picture(20, 20))
        with self.assertRaises(trash.TrashError):
            trash.restore(first)
        self.assertEqual(self.stored(path).size, (20, 20))
        self.assertTrue(os.path.exists(first.file))

    def test_nothing_is_deleted_when_the_trash_fails(self):
        path = self.make("a.jpg")
        with mock.patch("trash.os.rename", side_effect=OSError(18, "Invalid cross-device link")), self.assertRaises(trash.TrashError):
            trash.move(path)
        self.assertTrue(os.path.exists(path))

    def test_another_drive_has_its_own_trash(self):
        path = self.make("a.jpg")
        with mock.patch("trash._device", return_value=-1), mock.patch("trash._mount_point", return_value=str(self.dir)):
            item = trash.move(path)
        self.assertEqual(os.path.dirname(item.file), str(self.dir / f".Trash-{os.getuid()}" / "files"))
        self.assertIn("Path=a.jpg\n", save.read_bytes(item.info).decode())
        trash.restore(item)
        self.assertTrue(os.path.exists(path))


class FolderTests(Files):
    def test_natural_order_and_only_pictures(self):
        for name in ("10.jpg", "2.JPG", "1.jpeg", "notes.txt", ".hidden.jpg", "b2.png", "B10.png", "²a.png", "x.avif"):
            (self.dir / name).write_bytes(b"x")
        (self.dir / "folder.jpg").mkdir()
        os.symlink("/nowhere", self.dir / "dead.jpg")
        self.assertEqual([os.path.basename(p) for p in folders.list_folder(str(self.dir))],
                         ["1.jpeg", "2.JPG", "10.jpg", "b2.png", "B10.png", "x.avif", "²a.png"])


if __name__ == "__main__":
    sandbox.run()
