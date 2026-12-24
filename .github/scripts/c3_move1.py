#!/usr/bin/env python3
"""C3 move 1: even out attr/current timing in KernelSU-Next's selinux_hide.c.

In ``my_setprocattr`` the current code first calls ``security_context_to_sid_live``
(a fast path) and only runs the full ``__security_context_to_sid_with_policy``
backup+live dual parse when that returns ``-EAGAIN`` (a hidden ksu/ksu_file
type).  An invalid type fails the fast path immediately, so a hidden type costs
one extra full parse -- the Duck 1220 setprocattr timing side-channel.

Move 1 drops the fast path and routes *every* context through the single dual
parse, so a hidden ksu/ksu_file type and an invalid type do the same work.  The
``\\n``-prefix rewrite (move 2) is intentionally left out.

Behaviour is unchanged otherwise: ksu/ksu_file resolves in the backup policy but
fails the live policy, so it still returns ``EINVAL`` exactly as the ``-EAGAIN``
path did.  ``security_context_to_sid_live`` stays defined and used by the
inode_setxattr path, so this does not orphan it.
"""
import sys


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: c3_move1.py <path-to-selinux_hide.c>")
    path = sys.argv[1]
    lines = open(path).read().split("\n")

    anchor = "error = security_context_to_sid_live(value, size, &sid);"
    idx = [k for k, line in enumerate(lines) if line.strip() == anchor]
    if len(idx) != 1:
        sys.exit("ERROR: expected the live fast-path anchor exactly once, found %d" % len(idx))
    i = idx[0]

    def need(off, text):
        if lines[i + off].strip() != text:
            sys.exit("ERROR: unexpected line at +%d: %r" % (off, lines[i + off]))

    # Guard the exact block shape we are replacing (anchor .. closing brace).
    need(1, "if (error == -EAGAIN) {")
    need(7, "} else if (error) {")
    need(9, "}")

    ind = lines[i][: len(lines[i]) - len(lines[i].lstrip())]
    call = "error2 = __security_context_to_sid_with_policy(backup_sepolicy, value, size, &tmp_sid, SECSID_NULL,"
    cont = " " * (len(ind) + len("error2 = __security_context_to_sid_with_policy(")) + "GFP_KERNEL, &sid, &error);"
    new = [
        ind + "// C3 move 1: route every context through the one backup+live dual parse so a",
        ind + "// hidden ksu/ksu_file type and an invalid type cost the same (attr/current",
        ind + "// timing side-channel). ksu/ksu_file resolves in backup but fails live, so it",
        ind + "// still returns EINVAL, exactly as the -EAGAIN path did before.",
        ind + call,
        cont,
        ind + "if (error2 || error)",
        ind + "    return error2 ?: error;",
    ]

    lines = lines[:i] + new + lines[i + 10:]
    out = "\n".join(lines)

    if anchor in out:
        sys.exit("ERROR: live fast-path anchor still present after edit")
    if "C3 move 1" not in out:
        sys.exit("ERROR: C3 marker missing after edit")

    open(path, "w").write(out)
    print("C3 move 1 applied to %s (block was at line %d)" % (path, i + 1))


if __name__ == "__main__":
    main()
