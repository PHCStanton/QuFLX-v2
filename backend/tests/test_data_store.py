import pytest
import os
import json
from pathlib import Path
from unittest.mock import patch
from backend.utils.data_store import (
    get_candle_path,
    get_session_path,
    generate_session_id,
    timeframe_to_str,
    log_session,
    read_candles,
    upsert_candles,
)

def test_timeframe_to_str():
    # Canonical storage is always minute form (matches history writers).
    assert timeframe_to_str(1) == "1m"
    assert timeframe_to_str(3) == "3m"
    assert timeframe_to_str(5) == "5m"
    assert timeframe_to_str(15) == "15m"
    assert timeframe_to_str(30) == "30m"
    assert timeframe_to_str(60) == "60m"
    assert timeframe_to_str(240) == "240m"
    assert timeframe_to_str(1440) == "1440m"
    assert timeframe_to_str(2) == "2m"


def test_normalize_timeframe_str_aliases():
    from backend.utils.data_store import normalize_timeframe_str, timeframe_path_candidates

    assert normalize_timeframe_str("1h") == "60m"
    assert normalize_timeframe_str("60m") == "60m"
    assert normalize_timeframe_str("4h") == "240m"
    assert normalize_timeframe_str("1d") == "1440m"
    assert normalize_timeframe_str("15m") == "15m"
    assert normalize_timeframe_str("60") == "60m"

    assert timeframe_path_candidates("1h")[0] == "60m"
    assert "1h" in timeframe_path_candidates("1h")
    assert timeframe_path_candidates("60m")[0] == "60m"


def test_get_candle_path_resolves_1h_to_60m_file(tmp_path):
    """Ask AI path used to look for *_1h.csv while history stores *_60m.csv."""
    with patch("backend.utils.data_store.CANDLES_DIR", tmp_path):
        sixty = tmp_path / "EURUSDOTC_60m.csv"
        sixty.write_text("timestamp,open,high,low,close\n", encoding="utf-8")

        # UI/AI may request 1h — must resolve to existing 60m file.
        resolved = get_candle_path("EURUSD_otc", "1h")
        assert resolved == sixty
        assert resolved.exists()

        # Direct 60m and minute integer form also work.
        assert get_candle_path("EURUSDOTC", "60m") == sixty
        assert get_candle_path("EURUSDOTC", timeframe_to_str(60)) == sixty

def test_generate_session_id():
    sid = generate_session_id()
    assert sid.startswith("sess_")
    assert len(sid) == 13

def test_get_paths():
    assert get_candle_path("EURUSDOTC", "1m").name == "EURUSDOTC_1m.csv"
    assert get_candle_path("audcad", "5m").name == "AUDCAD_5m.csv"
    assert get_candle_path("eurusd_otc", "1M").name == "EURUSDOTC_1m.csv"
    assert get_session_path().name == "sessions.jsonl"

def test_log_session(tmp_path):
    with patch("backend.utils.data_store.get_session_path") as mock_get_path:
        test_file = tmp_path / "sessions.jsonl"
        mock_get_path.return_value = test_file
        
        log_session({"session_id": "sess_123", "status": "complete"})
        log_session({"session_id": "sess_456", "status": "failed"})
        
        with open(test_file, "r", encoding="utf-8") as f:
            lines = f.readlines()
            assert len(lines) == 2
            assert json.loads(lines[0])["session_id"] == "sess_123"
            assert json.loads(lines[1])["status"] == "failed"

def test_upsert_and_read_candles(tmp_path):
    with patch("backend.utils.data_store.get_candle_path") as mock_get_path:
        test_file = tmp_path / "TEST_1m.csv"
        mock_get_path.return_value = test_file
        
        candles1 = [
            {"timestamp": 1600000100, "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5, "volume": 10},
            {"time": 1600000200, "open": 1.5, "high": 2.5, "low": 1.0, "close": 2.0, "volume": 20} # test 'time' key
        ]
        
        # Insert
        written = upsert_candles("TEST", "1m", candles1, "sess_1", "test_source")
        assert written == 2
        
        # Read
        res = read_candles("TEST", "1m")
        assert len(res) == 2
        assert res[0]["timestamp"] == 1600000100
        assert res[1]["timestamp"] == 1600000200
        assert res[0]["session_id"] == "sess_1"
        assert res[0]["source"] == "test_source"
        
        # Upsert with overlap and out-of-order
        candles2 = [
            {"timestamp": 1600000300, "open": 2.0, "high": 3.0, "low": 1.5, "close": 2.5, "volume": 30},
            {"timestamp": 1600000200, "open": 1.5, "high": 2.5, "low": 1.0, "close": 2.1, "volume": 25} # updated close/vol
        ]
        
        written2 = upsert_candles("TEST", "1m", candles2, "sess_2", "test_source2")
        assert written2 == 2
        
        # Read again
        res2 = read_candles("TEST", "1m")
        assert len(res2) == 3
        assert res2[0]["timestamp"] == 1600000100
        assert res2[1]["timestamp"] == 1600000200
        assert res2[1]["close"] == 2.1 # Should be updated
        assert res2[1]["session_id"] == "sess_2" # Updated session id
        assert res2[2]["timestamp"] == 1600000300
        
        # Read with limit
        res_limit = read_candles("TEST", "1m", limit=2)
        assert len(res_limit) == 2
        assert res_limit[0]["timestamp"] == 1600000200
        assert res_limit[1]["timestamp"] == 1600000300

def test_read_empty_or_nonexistent(tmp_path):
    with patch("backend.utils.data_store.get_candle_path") as mock_get_path:
        test_file = tmp_path / "NONEXISTENT_1m.csv"
        mock_get_path.return_value = test_file
        
        # Non-existent
        assert read_candles("NONEXISTENT", "1m") == []
        
        # Empty candles list in upsert
        assert upsert_candles("NONEXISTENT", "1m", [], "sess_0", "src") == 0

def test_delete_candles(tmp_path):
    from backend.utils.data_store import delete_candles
    
    with patch("backend.utils.data_store.CANDLES_DIR", tmp_path), \
         patch("backend.utils.data_store.get_candle_path", lambda asset, tf: tmp_path / f"{asset.upper()}_{tf}.csv"):
         
        file1 = tmp_path / "TESTDELETE_1m.csv"
        file5 = tmp_path / "TESTDELETE_5m.csv"
        file1.write_text("dummy content")
        file5.write_text("dummy content")
        
        assert file1.exists()
        assert file5.exists()
        
        deleted = delete_candles("TESTDELETE", "1m")
        assert deleted == 1
        assert not file1.exists()
        assert file5.exists()
        
        file1.write_text("dummy content")
        deleted_all = delete_candles("TESTDELETE")
        assert deleted_all == 2
        assert not file1.exists()
        assert not file5.exists()
        
        assert delete_candles("TESTDELETE") == 0

def test_upsert_candles_sanitizes_corrupt_data(tmp_path):
    from backend.utils.data_store import upsert_candles, read_candles
    
    with patch("backend.utils.data_store.CANDLES_DIR", tmp_path), \
         patch("backend.utils.data_store.get_candle_path", lambda asset, tf: tmp_path / f"{asset.upper()}_{tf}.csv"):
         
        file_path = tmp_path / "TESTSAN_1m.csv"
        lines = [
            "timestamp,open,high,low,close,volume,session_id,source,created_at",
            "1600001000,1.1,1.2,1.0,1.15,10,sess_1,src,2026-05-20T00:00:00Z",
            "Z,,,,,,,,",
        ]
        file_path.write_text("\n".join(lines) + "\n")
        
        new_candles = [
            {"timestamp": 1600002000, "open": 1.2, "high": 1.3, "low": 1.1, "close": 1.25, "volume": 20}
        ]
        
        written = upsert_candles("TESTSAN", "1m", new_candles, "sess_2", "src_2")
        assert written == 1
        
        res = read_candles("TESTSAN", "1m")
        assert len(res) == 2
        assert res[0]["timestamp"] == 1600001000
        assert res[1]["timestamp"] == 1600002000

def test_upsert_candles_skips_malformed_rows(tmp_path, caplog):
    caplog.set_level("WARNING")

    with patch("backend.utils.data_store.get_candle_path") as mock_get_path:
        test_file = tmp_path / "TESTBAD_1m.csv"
        mock_get_path.return_value = test_file

        candles = [
            {"timestamp": 1600000100, "open": 1.0, "high": 1.2, "low": 0.9, "close": 1.1, "volume": 10},
            {"open": 2.0, "high": 2.2, "low": 1.8, "close": 2.1},
            {"timestamp": 1600000300, "open": 3.0, "high": 3.2, "low": 2.8},
        ]

        written = upsert_candles("eurusd_otc", "1m", candles, "sess_bad", "src_bad")

        assert written == 1
        assert "Skipping malformed candle" in caplog.text

        res = read_candles("EURUSDOTC", "1m")
        assert len(res) == 1
        assert res[0]["timestamp"] == 1600000100
        assert res[0]["close"] == 1.1

def test_upsert_candles_removes_lock_file_after_success(tmp_path):
    with patch("backend.utils.data_store.get_candle_path") as mock_get_path:
        test_file = tmp_path / "TESTLOCK_1m.csv"
        mock_get_path.return_value = test_file

        written = upsert_candles(
            "TESTLOCK",
            "1m",
            [{"timestamp": 1700000100, "open": 1.0, "high": 1.2, "low": 0.9, "close": 1.1, "volume": 10}],
            "sess_lock",
            "src_lock",
        )

        assert written == 1
        assert test_file.exists()
        assert not test_file.with_suffix(test_file.suffix + ".lock").exists()

def test_upsert_candles_removes_lock_file_after_write_exception(tmp_path):
    with patch("backend.utils.data_store.get_candle_path") as mock_get_path, \
         patch("backend.utils.data_store.os.replace", side_effect=OSError("replace failed")):
        test_file = tmp_path / "TESTLOCKFAIL_1m.csv"
        mock_get_path.return_value = test_file

        with pytest.raises(RuntimeError, match="Failed to upsert candles"):
            upsert_candles(
                "TESTLOCKFAIL",
                "1m",
                [{"timestamp": 1700000200, "open": 1.0, "high": 1.2, "low": 0.9, "close": 1.1, "volume": 10}],
                "sess_lock_fail",
                "src_lock_fail",
            )

        assert not test_file.with_suffix(test_file.suffix + ".lock").exists()

def test_candle_file_lock_timeout_is_explicit(tmp_path):
    from backend.utils.data_store import _candle_file_lock

    test_file = tmp_path / "TESTTIMEOUT_1m.csv"
    lock_file = test_file.with_suffix(test_file.suffix + ".lock")
    lock_file.write_text("held", encoding="utf-8")

    with pytest.raises(TimeoutError, match="Timed out waiting for candle file lock"):
        with _candle_file_lock(test_file, timeout_s=0.0, poll_s=0.0):
            raise AssertionError("lock should not be acquired while sidecar exists")

    assert lock_file.exists()

def test_upsert_candles_sequential_overlaps_keep_all_rows_with_lock(tmp_path):
    with patch("backend.utils.data_store.get_candle_path") as mock_get_path:
        test_file = tmp_path / "TESTLOCKSEQ_1m.csv"
        mock_get_path.return_value = test_file

        first_written = upsert_candles(
            "TESTLOCKSEQ",
            "1m",
            [
                {"timestamp": 1700000100, "open": 1.0, "high": 1.2, "low": 0.9, "close": 1.1, "volume": 10},
                {"timestamp": 1700000160, "open": 1.1, "high": 1.3, "low": 1.0, "close": 1.2, "volume": 20},
            ],
            "sess_first",
            "src_first",
        )
        second_written = upsert_candles(
            "TESTLOCKSEQ",
            "1m",
            [
                {"timestamp": 1700000160, "open": 1.2, "high": 1.4, "low": 1.1, "close": 1.25, "volume": 25},
                {"timestamp": 1700000220, "open": 1.25, "high": 1.5, "low": 1.2, "close": 1.4, "volume": 30},
            ],
            "sess_second",
            "src_second",
        )

        rows = read_candles("TESTLOCKSEQ", "1m")

        assert first_written == 2
        assert second_written == 2
        assert [row["timestamp"] for row in rows] == [1700000100, 1700000160, 1700000220]
        assert rows[1]["close"] == 1.25
        assert rows[1]["session_id"] == "sess_second"
        assert not test_file.with_suffix(test_file.suffix + ".lock").exists()
