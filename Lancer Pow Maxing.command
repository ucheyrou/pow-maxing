#!/bin/zsh -l
# Double-cliquer pour ouvrir Pow Maxing. Fermer cette fenêtre l'arrête.
cd "$(dirname "$0")" || exit 1
if curl -s -o /dev/null -m 2 http://localhost:8010/; then open http://localhost:8010; exit 0; fi
for outil in node npm uv; do
  command -v $outil >/dev/null || { echo "Il manque « $outil » sur cet ordinateur."; read -k1 "?Appuyez sur une touche pour fermer."; exit 1; }
done
[ -d web/node_modules ] && [ -d pipeline/.venv ] || npm run installer
(for i in {1..60}; do curl -s -o /dev/null -m 1 http://localhost:8010/ && { open http://localhost:8010; break; }; sleep 1; done) &
npm start
