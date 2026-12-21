import uuid

import pytest

from src.main import parse_args

VALID_UUID = "11111111-1111-1111-1111-111111111111"

def test_parse_args_defaults():
    args = parse_args([])

    assert args.mode == "FULL"
    assert args.query == "data engineer"
    assert args.num_pages == 1
    assert args.reprocess_run_id is None
    assert args.orphan_timeout_minutes == 60

def test_parse_args_extract_only_custom_options():
    args = parse_args(["--mode", "EXTRACT_ONLY", 
                       "--query", "python backend", 
                       "--num-pages", "3", 
                       "--orphan-timeout-minutes", "30"])
    assert args.mode == "EXTRACT_ONLY"
    assert args.query == "python backend"
    assert args.num_pages == 3
    assert args.reprocess_run_id is None
    assert args.orphan_timeout_minutes == 30

def test_parse_args_transform_only_with_valid_uuid():
    args = parse_args(["--mode", "TRANSFORM_ONLY", "--reprocess-run-id", VALID_UUID])
    assert args.mode == "TRANSFORM_ONLY"
    assert isinstance(args.reprocess_run_id, uuid.UUID)
    assert str(args.reprocess_run_id) == VALID_UUID

@pytest.mark.parametrize("argv, expected_err", [(["--mode", "TRANSFORM_ONLY"],"--reprocess-run-id is required"), 
                                                (["--mode", "FULL", 
                                                  "--reprocess-run-id", VALID_UUID], "can only be used"), 
                                                (["--mode", "EXTRACT_ONLY", 
                                                  "--reprocess-run-id", VALID_UUID], "can only be used"), 
                                                (["--mode", "TRANSFORM_ONLY", 
                                                  "--reprocess-run-id", "not-a-uuid"], "invalid UUID value"), 
                                                (["--num-pages", "0"], "--num-pages"),
                                                (["--orphan-timeout-minutes", "0"], "--orphan-timeout-minutes"), 
                                                (["--mode", "INVALID"], "invalid choice"),
                                                (["--num-pages", "-5"], "--num-pages"),])
def test_parse_args_invalid_arguments(argv, expected_err, capsys):
    with pytest.raises(SystemExit) as exc_info:
        parse_args(argv)
    
    captured = capsys.readouterr()
    assert exc_info.value.code == 2
    assert expected_err in captured.err