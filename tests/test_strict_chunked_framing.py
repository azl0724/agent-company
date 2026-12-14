"""Strict chunk framing, independent of whether a body prefix parses as JSON."""

from http.client import HTTPException, HTTPResponse
import io
import json
import unittest

from agent_company._http_transport import complete_body
import test_transport_completion as transport


LIMIT = 1_048_576
LINE_LIMIT = 65_536


def chunk(data, extension=b""):
    return f"{len(data):X}".encode() + extension + b"\r\n" + data + b"\r\n"


class StrictChunkedCLITests(unittest.TestCase):
    cli = transport.HTTPCompletionTests.cli
    check_response = transport.HTTPCompletionTests.check_response

    def test_all_chunk_delimiters_require_crlf_for_success_and_error_status(self):
        body = json.dumps(transport.receipt()).encode()
        size = f"{len(body):X}".encode()
        cases = {
            "size-lf": size + b"\n" + body + b"\r\n0\r\n\r\n",
            "size-extension-lf": size + b";trace=synthetic\n" + body + b"\r\n0\r\n\r\n",
            "zero-lf": chunk(body) + b"0\n\r\n",
            "zero-extension-lf": chunk(body) + b"0;done=yes\n\r\n",
            "data-delimiter-xx": size + b"\r\n" + body + b"XX0\r\n\r\n",
            "data-delimiter-lf-lf": size + b"\r\n" + body + b"\n\n0\r\n\r\n",
        }
        for status in (200, 503):
            for case, wire in cases.items():
                with self.subTest(status=status, framing=case):
                    self.check_response(body, status=status, chunked=wire)

    def test_valid_multiple_chunks_extensions_and_trailers_keep_status_semantics(self):
        body = json.dumps(transport.receipt()).encode()
        first, second, last = body[:7], body[7:31], body[31:]
        cases = {
            "multiple": chunk(first) + chunk(second) + chunk(last) + b"0\r\n\r\n",
            "tokens": chunk(first, b";trace=synthetic;flag") + chunk(body[7:]) + b"0\r\n\r\n",
            "quoted-escape": chunk(body, b';note="quote:\\" slash:\\\\ space"') + b"0\r\n\r\n",
            "zero-extension-and-trailers": chunk(first) + chunk(body[7:])
                + b"0;done=yes\r\nX-Trace: synthetic\r\nX-Result: accepted\r\n\r\n",
        }
        for status in (200, 503):
            for case, wire in cases.items():
                with self.subTest(status=status, framing=case):
                    self.check_response(body, status=status, chunked=wire,
                                        expected_receipt=transport.receipt(),
                                        expected_exit=0 if status == 200 else 3)


class MemorySocket:
    def __init__(self, wire):
        self.wire = wire

    def makefile(self, mode):
        return io.BytesIO(self.wire)


def read_chunked(wire):
    response = HTTPResponse(MemorySocket(
        b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n" + wire))
    response.begin()
    try:
        return complete_body(response)
    finally:
        response.close()


class StrictChunkedMemoryTests(unittest.TestCase):
    def rejected(self, wire):
        with self.assertRaises((HTTPException, ValueError)):
            read_chunked(wire)

    def test_legal_quoted_values_obs_text_and_bws(self):
        extensions = (
            b';empty=""',
            b';note="a\\"b\\\\c"',
            b';note="\x80\xff"',
            b';note="\\\x80\\\xff"',
            b' \t; \tname \t= \t""\t;flag',
            b';flag\t; name = token',
        )
        for extension in extensions:
            with self.subTest(extension=extension):
                wire = chunk(b"x", extension) + b"0" + extension
                wire += b"\r\nX-Trace: \x80\t\xff\r\n\r\n"
                self.assertEqual(read_chunked(wire), b"x")

    def test_trailer_field_count_100_and_101(self):
        self.assertEqual(read_chunked(b"0\r\n" + b"X-Trace: synthetic\r\n" * 100 + b"\r\n"), b"")
        self.rejected(b"0\r\n" + b"X-Trace: synthetic\r\n" * 101 + b"\r\n")

    def test_trailer_line_65536_and_65537(self):
        line = b"X:" + b"a" * (LINE_LIMIT - 4) + b"\r\n"
        self.assertEqual(len(line), LINE_LIMIT)
        self.assertEqual(read_chunked(b"0\r\n" + line + b"\r\n"), b"")
        self.rejected(b"0\r\n" + b"X:a" + b"a" * (LINE_LIMIT - 4) + b"\r\n\r\n")

    def test_chunk_line_65536_and_65537(self):
        prefix = b"1;note="
        line = prefix + b"a" * (LINE_LIMIT - len(prefix) - 2) + b"\r\n"
        self.assertEqual(len(line), LINE_LIMIT)
        self.assertEqual(read_chunked(line + b"x\r\n0\r\n\r\n"), b"x")
        self.rejected(line[:-2] + b"a\r\nx\r\n0\r\n\r\n")

    def test_body_size_limit_applies_to_total_decoded_chunks(self):
        body = b"x" * LIMIT
        self.assertEqual(read_chunked(chunk(body) + b"0\r\n\r\n"), body)
        self.assertEqual(read_chunked(chunk(body[:-1]) + chunk(b"x") + b"0\r\n\r\n"), body)
        self.rejected(chunk(body + b"x") + b"0\r\n\r\n")
        self.rejected(chunk(body) + chunk(b"x") + b"0\r\n\r\n")

    def test_hex_size_requires_only_hex_digits(self):
        for size in (b"+1", b"-1", b"0x1", b" 1", b"1 ", b"1_0", b"g", b""):
            with self.subTest(size=size):
                self.rejected(size + b"\r\nx\r\n0\r\n\r\n")

    def test_chunk_extension_grammar_rejects_incomplete_or_invalid_values(self):
        for extension in (b";", b";=x", b";name=", b";name=bad value", b';name="unterminated',
                          b';name="escaped\\', b';name="ok"junk', b";bad\x00name=x",
                          b";name=\x01", b";name==value"):
            with self.subTest(extension=extension):
                self.rejected(chunk(b"x", extension) + b"0\r\n\r\n")

    def test_trailer_eof_and_bare_lf_remain_incomplete(self):
        for ending in (b"", b"\n", b"X: trace\r\n", b"X: trace\n\r\n"):
            with self.subTest(ending=ending):
                self.rejected(chunk(b"x") + b"0\r\n" + ending)


if __name__ == "__main__":
    unittest.main()
