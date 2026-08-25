//U0 SysHlt() -- KUtils.ZC. The x86 body is CLI then HLT in a loop. AArch64:
//mask everything and WFI forever. A pending-but-masked interrupt is a legal
//wake event, so this stays a loop rather than a single WFI.
			DAIFSET		15
@@05: 		WFI
			B			@@05
