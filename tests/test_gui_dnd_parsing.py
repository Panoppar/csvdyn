"""Regression test: tkinterdnd2's event.data must never be parsed with
Tcl's tk.splitlist(), since Tcl treats backslash as an escape character
and silently corrupts raw Windows paths. Found via a scripted drop test
that fed a real Windows path through the old implementation and saw it
come out mangled (E-IO-01, file not found)."""

from csvdyn.gui import _parse_dnd_file_list


def test_single_windows_path_without_spaces():
    data = r"C:\Users\PunPun\Desktop\Workspace\KMITL\DocProcessing\sample_data\appointmentlist.csv"
    assert _parse_dnd_file_list(data) == [data]


def test_single_path_with_spaces_is_braced():
    data = r"{C:\Users\Pun Pun\Documents\my file.csv}"
    assert _parse_dnd_file_list(data) == [r"C:\Users\Pun Pun\Documents\my file.csv"]


def test_multiple_paths_mixed_braced_and_plain():
    data = r"{C:\a b\x.csv} C:\no_spaces\y.csv {C:\c d\z.csv}"
    assert _parse_dnd_file_list(data) == [
        r"C:\a b\x.csv",
        r"C:\no_spaces\y.csv",
        r"C:\c d\z.csv",
    ]
