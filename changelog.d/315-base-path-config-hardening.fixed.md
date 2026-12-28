- Harden `base_path` config handling: in-process `config.php` changes are
  observed again, and reinstalling over a config with an explicit empty
  `base_path` keeps that key instead of falling back to path detection.
