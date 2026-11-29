/* SPDX-License-Identifier: GPL-2.0-or-later */
/*
 * W9: the AirDrop cell on the station's own channel is repaired after a station scan.
 *
 * Hardware, 2026-11-29 (w6 and w7): a cell started on the station's primary channel receives the broadcast AWDL
 * frames (PSF, MIF) at once. After any real station scan the firmware delivers only frames addressed to the cell
 * vdev's own MAC, never again the broadcast ones, until the cell is started anew; a cell started after earlier
 * scans hears normally both times this was tried. Asking for promiscuous receive in the scan (w7) changes nothing,
 * and this firmware does not advertise the PDEV promiscuous service (145) or the vdev RX filter service (105).
 *
 * So after each scan the cell is put back, with operations the driver already uses, at one of four strengths
 * (debug.qwz.nativescanfix): 1 = vdev up again, 2 = vdev down then up, 3 = vdev restart then up, 4 = the cell is
 * stopped and started (what the two observations above did). Which of 1 to 3 suffices is not known; 4 is the
 * observed one and costs an awdl0 link flap. A lighter step that fails is followed by 4.
 *
 * This header only decides WHEN: a scan's end asks for a repair, back-to-back scans (macOS sends two requests in
 * a row) are waited out, and nothing is asked for a cell that is not on the station's channel. No kernel
 * dependency, no clock read, no allocation: the caller (qwz_mon.c, in the gate) supplies the facts and the time.
 */
#ifndef QWZ_SCANFIX_H
#define QWZ_SCANFIX_H
#include <stdint.h>

#define QWZ_SCANFIX_SETTLE_NS	400000000ULL	/* the cell is left alone this long after a scan ended: the next request of the same sweep comes within milliseconds */
#define QWZ_SCANFIX_RETRY_NS	200000000ULL	/* asked again this much later when the task could not run it (a scan or a cell start in the way) */
#define QWZ_SCANFIX_LEVELS	4

struct qwz_scanfix_state {
	uint64_t due_ns;			/* when the repair may run; 0 = none asked */
	uint32_t asked, handed, run[QWZ_SCANFIX_LEVELS + 1], failed, escalated, dropped, deferred;
	int busy;				/* a repair is running: the cell sends nothing meanwhile */
	int last_level, last_error;
};

static inline int qwz_scanfix_level(int value)
{
	return value < 0 ? 0 : value > QWZ_SCANFIX_LEVELS ? QWZ_SCANFIX_LEVELS : value;
}

/* A station scan ended. `eligible`: a native cell is up on the station's primary channel and the switch is on. */
static inline void qwz_scanfix_scan_finished(struct qwz_scanfix_state *s, int eligible, uint64_t now)
{
	if (!eligible)
		return;
	s->due_ns = now + QWZ_SCANFIX_SETTLE_NS;
	++s->asked;
}

/*
 * From the cell's timer: 1 when the repair is to be handed to the task now (the request is then taken). A cell that
 * is no longer eligible drops its request; a scan that is running or asked for keeps it waiting, and its own end
 * pushes the time out again.
 */
static inline int qwz_scanfix_due(struct qwz_scanfix_state *s, int eligible, int scanning, uint64_t now)
{
	if (s->due_ns == 0 || s->busy)
		return 0;
	if (!eligible) {
		s->due_ns = 0;
		++s->dropped;
		return 0;
	}
	if (scanning || now < s->due_ns)
		return 0;
	s->due_ns = 0;
	++s->handed;
	return 1;
}

/* The task could not run it now (a scan began meanwhile, a cell start is in flight, the lock is taken). */
static inline void qwz_scanfix_defer(struct qwz_scanfix_state *s, uint64_t now)
{
	if (s->due_ns == 0)
		s->due_ns = now + QWZ_SCANFIX_RETRY_NS;
	++s->deferred;
}

/* The task ran one: which level, and what the last command answered. */
static inline void qwz_scanfix_ran(struct qwz_scanfix_state *s, int level, int error, int escalated)
{
	level = qwz_scanfix_level(level);
	++s->run[level];
	s->last_level = level;
	s->last_error = error;
	if (error)
		++s->failed;
	if (escalated)
		++s->escalated;
}
#endif
