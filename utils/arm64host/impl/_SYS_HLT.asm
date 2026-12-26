//U0 SysHlt(). A masked interrupt still ends WFI, hence the loop.
			DAIFSET		15
@@05: 		WFI
			B			@@05
