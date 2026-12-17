"""Tests for the variant 18 educational VM."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from uvm import (Instruction, OP_LE, OP_LOAD, OP_READ, OP_WRITE, decode,
                 encode, read_source, run_program)


class EncodingTests(unittest.TestCase):
    """Check byte sequences from the assignment specification."""

    def test_specification_encodings(self):
        cases = [
            (Instruction(OP_LOAD, 644), bytes.fromhex("47 28 00 00 00")),
            (Instruction(OP_READ, 7), bytes.fromhex("7D 00 00 00 00")),
            (Instruction(OP_WRITE), bytes.fromhex("06 00 00 00 00")),
            (Instruction(OP_LE, 13, 17), bytes.fromhex("D9 22 00 00 00")),
        ]
        for instruction, expected in cases:
            with self.subTest(instruction=instruction):
                self.assertEqual(encode(instruction), expected)
                self.assertEqual(decode(expected), instruction)

    def test_csv_parser(self):
        import io

        source = "LOAD,644\nREAD,7\nWRITE\nLE,13,17\n"
        program = read_source(io.StringIO(source))
        self.assertEqual(len(program), 4)


class ExecutionTests(unittest.TestCase):
    """Check command behavior and the required vector calculation."""

    def test_le_writes_boolean_result(self):
        memory = [0] * 65536
        memory[100] = 166
        code = b"".join([
            encode(Instruction(OP_LOAD, 200)),
            encode(Instruction(OP_LOAD, 166)),
            encode(Instruction(OP_LOAD, 100)),
            encode(Instruction(OP_LE, 0, 0)),
        ])
        result = run_program(code, memory)
        self.assertEqual(result[200], 1)

    def test_write_uses_top_stack_item_as_address(self):
        code = b"".join([
            encode(Instruction(OP_LOAD, 42)),
            encode(Instruction(OP_LOAD, 300)),
            encode(Instruction(OP_WRITE)),
        ])
        self.assertEqual(run_program(code)[300], 42)

    def test_vector_task(self):
        memory = [0] * 65536
        values = [100, 166, 200, 1, 165, 167, 0, 300]
        memory[100:108] = values
        code = bytearray()
        for index in range(len(values)):
            code.extend(encode(Instruction(OP_LOAD, 200 + index)))
            code.extend(encode(Instruction(OP_LOAD, 166)))
            code.extend(encode(Instruction(OP_LOAD, 100 + index)))
            code.extend(encode(Instruction(OP_LE, 0, 0)))
        result = run_program(bytes(code), memory)
        self.assertEqual(result[200:208], [1, 1, 0, 1, 1, 0, 1, 0])


if __name__ == "__main__":
    unittest.main()
