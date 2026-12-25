{ pkgs, ... }:

{
  languages.python = {
    enable = true;
    package = pkgs.python314;
    venv.enable = true;
    uv = {
      enable = true;
      sync.enable = true;
    };
  };

  packages = with pkgs; [
    ruff
    sonarqube-cli
    mypy
  ];

}
