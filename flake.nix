# ==================================================================================================
# assistant-bench Development Flake
# ==================================================================================================

{
  description = "assistant-bench development environment";

  # ------------------------------------------------------------------------------------------------
  # Inputs
  # ------------------------------------------------------------------------------------------------
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.05";

    devkit = {
      url = "github:hakulab/devkit/v3";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    # Only pure data and prompt files are imported, so these inputs skip their own flake inputs.
    agents-nix = {
      url = "github:hakulab/agents.nix";
      flake = false;
    };

    nixos-config = {
      url = "github:hakulab/nixos-config";
      flake = false;
    };
  };

  # ------------------------------------------------------------------------------------------------
  # Outputs
  # ------------------------------------------------------------------------------------------------
  outputs =
    {
      nixpkgs,
      devkit,
      agents-nix,
      nixos-config,
      ...
    }:
    devkit.lib.eachSystem devkit.lib.systems (
      system:
      let
        pkgs = nixpkgs.legacyPackages.${system};
        dk = devkit.lib.mkLib pkgs;

        # ------------------------------------------------------------------------------------------
        # nixos-config Export
        # ------------------------------------------------------------------------------------------
        modelsLib = import (agents-nix + "/lib/models.nix") { inherit (pkgs) lib; };
        prompts = import (agents-nix + "/lib/prompts.nix") { inherit (pkgs) lib; };

        nixosCatalog = import "${nixos-config}/data/llm-models.nix";
        catalog =
          nixosCatalog
          // modelsLib.extendCatalog {
            models = nixosCatalog.models or { };
            defaults = nixosCatalog.defaults or { };
          };

        promptRenderer = prompts.mkPromptRenderer {
          "@comments@\n" = agents-nix + "/assets/prompt-fragments/comments.md";
          "@phrasing@\n" = agents-nix + "/assets/prompt-fragments/phrasing.md";
          "@proseTics@\n" = agents-nix + "/assets/prompt-fragments/prose-tics.md";
          "@readOnly@\n" = agents-nix + "/assets/prompt-fragments/read-only.md";
        };

        # Omit Nix store paths so unrelated agents.nix or devkit bumps keep rendered prompts stable.
        baseInstructions = promptRenderer.renderPrompt {
          "@docsDir@" = "docs";
          "@devkitSource@" = "devkit";
        } (agents-nix + "/assets/instructions/instructions.md");

        nixosConfigExport = pkgs.writeText "nixos-config.json" (
          builtins.toJSON {
            inherit (nixos-config) rev;
            inherit catalog;

            instructions = {
              claudeCode = prompts.joinSections [
                baseInstructions
                (builtins.readFile (agents-nix + "/assets/instructions/claude-code.md"))
              ];

              codex = baseInstructions;
              omp = baseInstructions;
            };
          }
        );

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
              files = "\\.(astro|css|js|json|jsonc|ts|tsx|ya?ml)$";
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

          env.BENCH_NIXOS_CONFIG = nixosConfigExport;
        };

        # ------------------------------------------------------------------------------------------
        # Packages
        # ------------------------------------------------------------------------------------------
        packages.nixos-config = nixosConfigExport;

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
