"""Incremental SAP WebGUI steps; no business-changing actions."""


def select_pda_cockpit(page):
    """Select the PDA cockpit from the process cockpit selection screen."""
    page.get_by_role(
        "heading", name="Softproviding Core - Cockpit de datos de proceso"
    ).wait_for(state="visible")
    page.get_by_role("radio", name="Cockpit de datos PDA").check()
    page.get_by_role(
        "heading", name="Softproviding Core - Cockpit de datos PDA"
    ).wait_for(state="visible")
