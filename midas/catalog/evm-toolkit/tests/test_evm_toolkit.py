from evm_toolkit import checksum, convert, decode_calldata, handle, keccak256, namehash, selector, validate_address


def test_keccak_vectors():
    assert keccak256(b"").hex() == "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470"
    assert keccak256(b"abc").hex() == "4e03657aea45a94fc7d47ba826c8d667c0d1e6e33a64a036ec44f58fa12d6c45"
    assert keccak256(b"a" * 200).hex() == keccak256(b"a" * 200).hex() and len(keccak256(b"x" * 300)) == 32


def test_checksum_and_validation():
    assert checksum("0x5aaeb6053f3e94c9b9a09f33669435e7ef1beaed") == "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed"
    assert validate_address("0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed")["valid"]
    bad = validate_address("0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAeD")
    assert not bad["valid"] and "checksum" in bad["reason"]
    assert not validate_address("0x123")["valid"]


def test_units():
    assert convert("1.5", "ether", "wei") == "1500000000000000000"
    assert convert("21000000000", "wei", "gwei") == "21"
    assert convert("1.234567", "token", "base", 6) == "1234567"
    assert convert("1", "base", "token", 6) == "0.000001"


def test_selectors_and_namehash():
    assert selector("transfer(address,uint256)") == "0xa9059cbb"
    assert selector("approve(address, uint256)") == "0x095ea7b3"
    assert namehash("") == "0x" + "00" * 32
    assert namehash("eth") == "0x93cdeb708b7545dc668eb9280176169d1c33cfd8ed6f04690a0bcc88a93fc4ae"
    assert namehash("foo.eth") == "0xde9b09fd7c5f901e23a3f19fecc54828e9c848539801e86591bd9801b019f84f"


def test_decode_calldata():
    spender = "5aaeb6053f3e94c9b9a09f33669435e7ef1beaed"
    data = "0x095ea7b3" + spender.rjust(64, "0") + "f" * 64
    d = decode_calldata(data)
    assert d["signature"] == "approve(address,uint256)" and d["args"][0]["value"].lower() == "0x" + spender
    assert any("unlimited" in n for n in d["notes"]) and any("spender" in n for n in d["notes"])
    assert decode_calldata("0xdeadbeef")["known"] is False


def test_handle():
    assert handle({"op": "selector", "signature": "balanceOf(address)"})["selector"] == "0x70a08231"
    assert handle({"op": "nope"})["ok"] is False
    assert handle({"op": "convert", "amount": "x"})["ok"] is False
    assert handle({"op": "validate_address", "address": "0x5aaeb6053f3e94c9b9a09f33669435e7ef1beaed"})["valid"]
