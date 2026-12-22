' zap-claude: inicia o gateway escondido quando o Windows entra. Copie para a pasta Inicializar (shell:startup).
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = sh.ExpandEnvironmentStrings("%USERPROFILE%") & "\zap-claude"
sh.Run "cmd /c node gateway.js >> gateway.out 2>&1", 0, False
