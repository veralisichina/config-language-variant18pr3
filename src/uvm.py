"""Assembler and interpreter for educational VM, variant 18."""

from __future__ import annotations

import argparse
import csv
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

INSTRUCTION_SIZE = 5
WORD_BITS = 40
WORD_MASK = (1 << WORD_BITS) - 1
MEMORY_SIZE = 1 << 16
OP_LOAD = 7
OP_READ = 13
OP_WRITE = 6
OP_LE = 9


@dataclass(frozen=True)
class Instruction:
    """One decoded virtual-machine instruction."""

    opcode: int
    b: int = 0
    c: int = 0


def require_range(value: int, maximum: int, field: str) -> None:
    """Validate that a non-negative integer fits in a field."""
    if value < 0 or value > maximum:
        raise ValueError(f"{field} must be between 0 and {maximum}")


def assemble_row(row: list[str], line_number: int) -> Instruction:
    """Parse one CSV row into an instruction."""
    if not row or all(not cell.strip() for cell in row):
        raise ValueError(f"line {line_number}: empty instruction")
    op = row[0].strip().upper()
    values = [cell.strip() for cell in row[1:]]
    try:
        if op == "LOAD" and len(values) == 1:
            value = int(values[0], 0)
            require_range(value, (1 << 31) - 1, "constant")
            return Instruction(OP_LOAD, value)
        if op == "READ" and len(values) == 1:
            offset = int(values[0], 0)
            require_range(offset, 31, "READ offset")
            return Instruction(OP_READ, offset)
        if op == "WRITE" and not values:
            return Instruction(OP_WRITE)
        if op == "LE" and len(values) == 2:
            b, c = (int(value, 0) for value in values)
            require_range(b, 31, "LE B offset")
            require_range(c, 31, "LE C offset")
            return Instruction(OP_LE, b, c)
    except ValueError as error:
        raise ValueError(f"line {line_number}: {error}") from error
    raise ValueError(f"line {line_number}: invalid instruction {row!r}")


def read_source(source: TextIO) -> list[Instruction]:
    """Read a CSV assembly source file."""
    instructions = []
    for number, row in enumerate(csv.reader(source), start=1):
        if row and row[0].strip().startswith("#"):
            continue
        instructions.append(assemble_row(row, number))
    return instructions


def encode(instruction: Instruction) -> bytes:
    """Encode an instruction as a 40-bit little-endian word."""
    word = instruction.opcode | (instruction.b << 4)
    if instruction.opcode == OP_LE:
        word |= instruction.c << 9
    return word.to_bytes(INSTRUCTION_SIZE, "little")


def decode(data: bytes) -> Instruction:
    """Decode one 5-byte machine instruction."""
    if len(data) != INSTRUCTION_SIZE:
        raise ValueError("instruction must contain exactly 5 bytes")
    word = int.from_bytes(data, "little")
    opcode = word & 0xF
    b = (word >> 4) & ((1 << 31) - 1)
    c = (word >> 9) & 31
    if opcode not in {OP_LOAD, OP_READ, OP_WRITE, OP_LE}:
        raise ValueError(f"unknown opcode {opcode}")
    if opcode == OP_LE and word >> 14:
        raise ValueError("reserved bits in LE instruction must be zero")
    if opcode in {OP_READ, OP_WRITE} and word >> 9:
        raise ValueError("reserved bits must be zero")
    if opcode == OP_READ and b > 31:
        raise ValueError("READ offset does not fit its 5-bit field")
    if opcode == OP_WRITE and b:
        raise ValueError("WRITE instruction cannot contain operands")
    if opcode in {OP_READ, OP_LE}:
        b &= 31
    if opcode != OP_LE:
        c = 0
    return Instruction(opcode, b, c)


def encode_program(instructions: list[Instruction]) -> bytes:
    """Encode an instruction list as machine code."""
    return b"".join(encode(item) for item in instructions)


def run_program(code: bytes, memory: list[int] | None = None) -> list[int]:
    """Execute machine code and return the resulting data memory."""
    if len(code) % INSTRUCTION_SIZE:
        raise ValueError("binary program size must be a multiple of 5 bytes")
    data_memory = memory if memory is not None else [0] * MEMORY_SIZE
    if len(data_memory) != MEMORY_SIZE:
        raise ValueError("memory must contain exactly 65536 cells")
    stack: list[int] = []
    for offset in range(0, len(code), INSTRUCTION_SIZE):
        instruction = decode(code[offset:offset + INSTRUCTION_SIZE])
        if instruction.opcode == OP_LOAD:
            stack.append(instruction.b)
        elif instruction.opcode == OP_READ:
            address = pop(stack) + instruction.b
            stack.append(read_memory(data_memory, address))
        elif instruction.opcode == OP_WRITE:
            address = pop(stack)
            value = pop(stack)
            write_memory(data_memory, address, value)
        else:
            source = pop(stack)
            left = read_memory(data_memory, source + instruction.c)
            right = pop(stack)
            destination = pop(stack) + instruction.b
            write_memory(data_memory, destination, int(left <= right))
    return data_memory


def pop(stack: list[int]) -> int:
    """Pop a value or raise a clear stack-underflow error."""
    if not stack:
        raise ValueError("stack underflow")
    return stack.pop()


def read_memory(memory: list[int], address: int) -> int:
    """Read one cell after checking the address."""
    require_range(address, len(memory) - 1, "memory address")
    return memory[address]


def write_memory(memory: list[int], address: int, value: int) -> None:
    """Write one cell after checking the address."""
    require_range(address, len(memory) - 1, "memory address")
    memory[address] = value


def write_dump(memory: list[int], path: Path, start: int, end: int) -> None:
    """Save an inclusive memory range to a two-column CSV file."""
    require_range(start, len(memory) - 1, "start address")
    require_range(end, len(memory) - 1, "end address")
    if start > end:
        raise ValueError("start address must not exceed end address")
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(["address", "value"])
        writer.writerows((address, memory[address])
                         for address in range(start, end + 1))


def assemble_command(args: argparse.Namespace) -> int:
    """Assemble CSV source into a binary file."""
    with args.source.open(encoding="utf-8", newline="") as source:
        instructions = read_source(source)
    machine_code = encode_program(instructions)
    args.output.write_bytes(machine_code)
    print(f"Assembled {len(instructions)} instruction(s)")
    if args.test:
        for item in instructions:
            fields = f"A={item.opcode}"
            if item.opcode in {OP_LOAD, OP_READ}:
                fields += f", B={item.b}"
            if item.opcode == OP_LE:
                fields += f", B={item.b}"
                fields += f", C={item.c}"
            print(fields)
            print(", ".join(f"0x{byte:02X}" for byte in encode(item)))
    return 0


def interpret_command(args: argparse.Namespace) -> int:
    """Execute a binary program and save a memory dump."""
    memory = run_program(args.binary.read_bytes())
    write_dump(memory, args.dump, args.start, args.end)
    print(f"Wrote memory addresses {args.start}..{args.end} to {args.dump}")
    return 0


def create_parser() -> argparse.ArgumentParser:
    """Create the command-line argument parser."""
    parser = argparse.ArgumentParser(description="Variant 18 educational VM")
    commands = parser.add_subparsers(dest="command", required=True)
    assembler = commands.add_parser("assemble", help="assemble CSV source")
    assembler.add_argument("source", type=Path)
    assembler.add_argument("output", type=Path)
    assembler.add_argument("--test", action="store_true")
    assembler.set_defaults(handler=assemble_command)
    interpreter = commands.add_parser("run", help="execute machine code")
    interpreter.add_argument("binary", type=Path)
    interpreter.add_argument("dump", type=Path)
    interpreter.add_argument("--start", type=int, default=0)
    interpreter.add_argument("--end", type=int, default=255)
    interpreter.set_defaults(handler=interpret_command)
    return parser


def main() -> int:
    """Run the selected CLI command and report input errors."""
    parser = create_parser()
    args = parser.parse_args()
    try:
        return args.handler(args)
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
