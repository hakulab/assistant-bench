# ==================================================================================================
# assistant-bench Development Flake
# ==================================================================================================

{
  description = "assistant-bench development environment";

  # ------------------------------------------------------------------------------------------------
  # Inputs
  # ------------------------------------------------------------------------------------------------
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.11";

    devkit = {
      url = "github:hakulab/devkit/v11";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  # ------------------------------------------------------------------------------------------------
  # Outputs
  # ------------------------------------------------------------------------------------------------
  outputs =
    {
      nixpkgs,
      devkit,
      ...
    }:
    devkit.lib.eachSystem devkit.lib.systems (
      system:
      let
        pkgs = nixpkgs.legacyPackages.${system};
        dk = devkit.lib.mkLib pkgs;

        # ------------------------------------------------------------------------------------------
        # Pre-commit Hooks
        # ------------------------------------------------------------------------------------------
        preCommit = dk.preCommit {
          src = ./.;
          hooks = {
            lychee.enable = true;
            markdownlint-cli2.settings.configPath = ".markdownlint-cli2.jsonc";
            mypy.enable = true;
            ruff.enable = true;
            ruff-format.enable = true;
            shellcheck.enable = true;
            shfmt.enable = true;
            taplo.enable = true;

            prettier = {
              enable = true;
              package = dk.nodeTool "prettier";
              files = "\\.(astro|css|js|jsx|mjs|cjs|ts|tsx|mts|cts|json|jsonc|ya?ml)$";
            };
          };
        };

        # ------------------------------------------------------------------------------------------
        # GitLab Pages Toolchain
        # ------------------------------------------------------------------------------------------
        inherit (dk.nodeToolchain) pnpm;
        nodeMajor = pkgs.lib.versions.major dk.nodeToolchain.nodejs.version;

        pagesVariable = name: ".pages.variables.${name} // .variables.${name}";

        pagesCheck =
          name: label: query: pattern: expected:
          pkgs.runCommand name { nativeBuildInputs = [ pkgs.yq-go ]; } ''
            value=$(yq '${query}' ${./.gitlab/ci/pages.yml})
            if [[ "$value" != ${pattern} ]]; then
              echo "${label} in .gitlab/ci/pages.yml is $value, but the dev shell has" \
                "${expected}." >&2
              exit 1
            fi
            touch "$out"
          '';
      in
      {
        # ------------------------------------------------------------------------------------------
        # Dev Shell
        # ------------------------------------------------------------------------------------------
        devShells.default = pkgs.mkShell {
          name = "assistant-bench-dev";

          packages = builtins.attrValues dk.nodeToolchain ++ builtins.attrValues dk.uvToolchain;
          inputsFrom = [ preCommit ];
        };

        # ------------------------------------------------------------------------------------------
        # Checks
        # ------------------------------------------------------------------------------------------
        checks = {
          pages-pnpm =
            pagesCheck "pages-pnpm" "BENCH_PNPM_VERSION" (pagesVariable "BENCH_PNPM_VERSION") pnpm.version
              "pnpm ${pnpm.version}";

          pages-node =
            pagesCheck "pages-node" "The pages job's image"
              "(${pagesVariable "BENCH_NODE_IMAGE"}) as $v | (.pages.image // .image) | sub(\"\\$BENCH_NODE_IMAGE\"; $v)"
              "node:${nodeMajor}-*"
              "Node.js ${nodeMajor}";
        };

        # ------------------------------------------------------------------------------------------
        # Formatter
        # ------------------------------------------------------------------------------------------
        formatter = pkgs.nixfmt-tree;
      }
    );
}
