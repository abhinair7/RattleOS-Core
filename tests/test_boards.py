"""Boards: the crash reader on a real Arm program, and the J-Link steps with a stand-in for the probe. No chip was used."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from launcher import boards

ELF = Path(__file__).parent / "fixtures/board.elf"
PROJECT = """<!DOCTYPE CrossStudio_Project_File>
<solution Name="blink"><configuration Name="Debug" /><configuration Name="Release" /><configuration Name="Common" hidden="Yes" />
<project Name="blink"><configuration Name="Common" arm_target_device_name="STM32F407VG" linker_section_placements_segments="FLASH RX 0x08000000 0x00100000;RAM RWX 0x20000000 0x00020000" /></project></solution>"""


class BoardsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home, self.ran, self.says = Path(folder.name), [], "O.K."
        self.boards = boards.Boards(self.home, lambda *a: self.ran.append(a), self.probe)
        found = mock.patch.object(boards, "find", side_effect=lambda name: f"/x/{name}")
        found.start()
        self.addCleanup(found.stop)

    def probe(self, words, folder, seconds):
        """Does what J-Link Commander does with a script, as far as files go."""
        script = (Path(folder) / "run.jlink").read_text().splitlines()
        self.ran.append(script)
        for line in script:
            if line.startswith("savebin"):
                name, _, size = line[8:].split(", ")
                (Path(folder) / name).write_bytes(b"\xff" * int(size, 16))
            if line.startswith("load"):
                assert (Path(folder) / line.split()[1].strip(",")).is_file()
        return 0, self.says if isinstance(self.says, str) else self.says.pop(0)

    def crash(self, text):
        return self.boards.do({"do": "crash", "file": str(ELF), "text": text})

    def test_a_crash_is_led_back_to_its_line(self):
        seen = self.crash("HardFault! CFSR = 0x02000000, HFSR=40000000\nPC: 08000014 LR: 0x08000039")
        self.assertEqual((seen["pc"]["function"], seen["pc"]["file"], seen["pc"]["line"]), ("divide", "board.c", 9))
        self.assertEqual((seen["from"]["function"], seen["causes"][0]["name"]), ("reset", "DIVBYZERO"))
        seen = self.crash("CFSR=0x00008200 BFAR=0x00000004 PC=0x08000014")
        self.assertEqual((seen["address"], seen["near_zero"]), ("0x00000004", True))
        self.assertIsNone(self.crash("CFSR=0x00000200 BFAR=0x00000004 PC=0x08000014")["address"])  # The address counts only when its bit is set.
        with self.assertRaises(ValueError):
            self.crash("it broke")

    def test_the_frame_is_found_under_what_the_handler_saved(self):
        self.says = ["PC = 0800003C\nMSP= 2001FF00, PSP= 00000000, R14(LR) = FFFFFFF9\nE000ED28 = 02000000 40000000 00000000 E000ED34 E000ED38\n",
                     "J-Link>mem32 0x2001FF00, 40\n2001FF00 = 00000007 FFFFFFF9 00000001 00000000 \n2001FF10 = 00000003 00000004 00000005 08000039 \n2001FF20 = 08000014 61000000 00000000 00000000 \n"]
        seen = self.boards.do({"do": "catch", "chip": "STM32F407VG", "file": str(ELF)})
        self.assertEqual((seen["frame"], seen["pc"]["line"], seen["from"]["function"]), (True, 9, "reset"))
        self.says = "PC = 0800003C\nMSP= 2001FF00, R14(LR) = 08000039\n"
        with self.assertRaisesRegex(ValueError, "hasn't crashed"):
            self.boards.do({"do": "catch", "chip": "STM32F407VG", "file": str(ELF)})

    def test_a_flash_keeps_the_old_program_and_puts_it_back(self):
        done = self.boards.do({"do": "flash", "chip": "STM32F407VG", "file": str(ELF)})["flash"]
        script = self.ran[0]
        self.assertLess(next(i for i, s in enumerate(script) if s.startswith("savebin")), script.index("loadfile program.elf"))
        self.assertEqual(done["before"], [[0x08000000, 262]])
        self.boards.do({"do": "back", "id": done["id"]})
        self.assertIn("loadbin before-0.bin, 0x8000000", self.ran[1])
        self.assertEqual(self.boards.view()["flashes"][0]["id"], done["id"])
        self.assertEqual(self.boards.do({"do": "crash", "id": done["id"], "text": "CFSR=0x02000000 PC=0x08000014"})["pc"]["line"], 9)

    def test_what_goes_wrong_is_said_and_nothing_is_noted(self):
        self.says = "Connecting...\nCannot connect to target.\n"
        with self.assertRaisesRegex(ValueError, "Cannot connect"):
            self.boards.do({"do": "flash", "chip": "STM32F407VG", "file": str(ELF)})
        self.assertEqual(self.boards.flashes(), [])
        for chip in ("", "A; erase", "x\nerase", "../x"):
            with self.assertRaises(ValueError):
                self.boards.do({"do": "flash", "chip": chip, "file": str(ELF)})
        with self.assertRaises(ValueError):
            self.boards.do({"do": "back", "id": "../../x"})

    def test_a_segger_project_is_read(self):
        (self.home / "blink.emProject").write_text(PROJECT)
        (self.home / "Output").mkdir()
        (self.home / "Output/blink.elf").write_bytes(ELF.read_bytes())
        seen = self.boards.do({"do": "open", "path": str(self.home)})
        self.assertEqual((seen["chip"], seen["configurations"], seen["sizes"]), ("STM32F407VG", ["Debug", "Release"], {"flash": 0x100000, "ram": 0x20000}))
        self.assertEqual(seen["programs"][0]["name"], "Output/blink.elf")

    def test_probes_are_told_apart(self):
        with mock.patch.object(boards, "usb", return_value=[(0x1366, 0x0105, "000801012345"), (0x0483, 0x374B, "x"), (0x05AC, 1, "")]):
            self.assertEqual([(p["name"], p["serial"]) for p in boards.probes()], [("SEGGER J-Link", "801012345"), ("ST-LINK", "x")])

    def test_a_damaged_program_never_stops_the_engine(self):
        raw = ELF.read_bytes()
        bad = self.home / "bad.elf"
        for at in range(0, len(raw), 41):
            for value in (0, 0xFF):
                bad.write_bytes(raw[:at] + bytes([value]) * 4 + raw[at + 4:])
                try:
                    self.boards.do({"do": "crash", "file": str(bad), "text": "CFSR=1 PC=0x08000014"})
                except json.JSONDecodeError:
                    self.fail(f"The engine stopped on byte {at}")
                except ValueError:
                    pass


if __name__ == "__main__":
    unittest.main()
