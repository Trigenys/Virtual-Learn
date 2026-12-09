/* DC-02 diagnostic only: disposable local fixture, never a business database.
 * This is a capability probe, not a binding, FFI layer or production gate. */
#include <sqlite3.h>
#include <stdio.h>
#include <string.h>

static int scalar(sqlite3 *db, const char *sql, const char *expected) {
    sqlite3_stmt *stmt = NULL;
    int ok = 0;
    if (sqlite3_prepare_v2(db, sql, -1, &stmt, NULL) == SQLITE_OK &&
        sqlite3_step(stmt) == SQLITE_ROW) {
        const unsigned char *value = sqlite3_column_text(stmt, 0);
        ok = value && strcmp((const char *)value, expected) == 0 &&
             sqlite3_step(stmt) == SQLITE_DONE;
    }
    sqlite3_finalize(stmt);
    return ok;
}

int main(int argc, char **argv) {
    sqlite3 *db = NULL;
    int readonly, flags, actual, rc, result = 2;
    if (argc != 4 || (strcmp(argv[1], "reader") && strcmp(argv[1], "writer")) ||
        (strcmp(argv[3], "wal") && strcmp(argv[3], "delete"))) return 64;
    readonly = strcmp(argv[1], "reader") == 0;
    flags = (readonly ? SQLITE_OPEN_READONLY : SQLITE_OPEN_READWRITE) |
        SQLITE_OPEN_PRIVATECACHE | SQLITE_OPEN_NOFOLLOW;
    /* No URI or CREATE. The caller provides only a trusted fixture path. */
    rc = sqlite3_open_v2(argv[2], &db, flags, NULL);
    if (rc != SQLITE_OK) { puts("OPEN_REFUSED"); goto done; }
    actual = sqlite3_db_readonly(db, "main");
    if (actual != readonly) { puts("MODE_MISMATCH"); goto done; }
    if (!scalar(db, "PRAGMA journal_mode", argv[3]) ||
        !scalar(db, "PRAGMA application_id", "123456") ||
        !scalar(db, "PRAGMA user_version", "7")) {
        puts("IDENTITY_OR_JOURNAL_MISMATCH"); goto done;
    }
    /* Test that the reader is native RO, even without query_only. */
    if (readonly) {
        rc = sqlite3_exec(db, "INSERT INTO fixture VALUES (99)", NULL, NULL, NULL);
        if ((rc & 0xff) != SQLITE_READONLY) { puts("READONLY_NOT_ENFORCED"); goto done; }
    } else {
        /* Probe writes only inside a transaction that is always rolled back. */
        rc = sqlite3_exec(db, "BEGIN IMMEDIATE; INSERT INTO fixture VALUES (99); ROLLBACK;", NULL, NULL, NULL);
        if (rc != SQLITE_OK) { puts("WRITE_PROBE_FAILED"); goto done; }
    }
    puts("FIXTURE_ADMITTED");
    result = 0;
done:
    if (db && !sqlite3_get_autocommit(db)) sqlite3_exec(db, "ROLLBACK", NULL, NULL, NULL);
    if (sqlite3_close(db) != SQLITE_OK) return 3;
    return result;
}
