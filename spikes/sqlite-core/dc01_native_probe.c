/* Standalone diagnostic against the linked SQLite library. No business DB. */
#include <sqlite3.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>

static int scalar(sqlite3 *db, const char *sql, sqlite3_int64 expected) {
    sqlite3_stmt *s = NULL;
    int ok = sqlite3_prepare_v2(db, sql, -1, &s, NULL) == SQLITE_OK &&
             sqlite3_step(s) == SQLITE_ROW && sqlite3_column_type(s, 0) == SQLITE_INTEGER &&
             sqlite3_column_int64(s, 0) == expected && sqlite3_step(s) == SQLITE_DONE;
    sqlite3_finalize(s);
    return ok;
}
static int setting(sqlite3 *db, int op, int value) {
    int actual = -1;
    return sqlite3_db_config(db, op, value, &actual) == SQLITE_OK && actual == value;
}
static int binding(sqlite3 *db) {
    sqlite3_stmt *s = NULL;
    unsigned char uuid[16] = {0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15};
    int ok = sqlite3_prepare_v2(db, "SELECT ?1,?2", -1, &s, NULL) == SQLITE_OK &&
        sqlite3_bind_int64(s, 1, 9223372036854775807LL) == SQLITE_OK &&
        sqlite3_bind_blob(s, 2, uuid, 16, SQLITE_TRANSIENT) == SQLITE_OK &&
        sqlite3_step(s) == SQLITE_ROW && sqlite3_column_type(s,0)==SQLITE_INTEGER &&
        sqlite3_column_int64(s,0)==9223372036854775807LL &&
        sqlite3_column_type(s,1)==SQLITE_BLOB && sqlite3_column_bytes(s,1)==16 &&
        memcmp(sqlite3_column_blob(s,1),uuid,16)==0 && sqlite3_step(s)==SQLITE_DONE;
    sqlite3_finalize(s);
    return ok;
}
static int check(const char *name, int ok) {
    printf("%s=%s\n", name, ok ? "PASS" : "FAIL");
    return ok;
}
int main(int argc, char **argv) {
    sqlite3 *db = NULL;
    int ok = 1, n = 0;
    const char *opt;
    if (argc > 2 || (argc == 2 && !argv[1][0])) return 64;
    printf("version=%s\nsource_id=%s\nheader_version=%s\n",sqlite3_libversion(),sqlite3_sourceid(),SQLITE_VERSION);
    while ((opt = sqlite3_compileoption_get(n++)) != NULL) printf("compile_option=%s\n",opt);
    ok &= check("minimum_candidate_3_54_1",sqlite3_libversion_number()>=3054001);
    ok &= check("header_runtime_match",SQLITE_VERSION_NUMBER==sqlite3_libversion_number() && strcmp(SQLITE_SOURCE_ID,sqlite3_sourceid())==0);
    if (argc == 2) ok &= check("approved_source_id",strcmp(argv[1],sqlite3_sourceid())==0);
    else { puts("approved_source_id=NOT_SUPPLIED"); ok=0; }
    if (sqlite3_open_v2(":memory:",&db,SQLITE_OPEN_READWRITE|SQLITE_OPEN_CREATE|SQLITE_OPEN_PRIVATECACHE,NULL)!=SQLITE_OK) {
        sqlite3_close(db); return 3;
    }
    ok &= check("native_rw",sqlite3_db_readonly(db,"main")==0);
    ok &= check("foreign_keys",setting(db,SQLITE_DBCONFIG_ENABLE_FKEY,1) && scalar(db,"PRAGMA foreign_keys",1));
    ok &= check("defensive",setting(db,SQLITE_DBCONFIG_DEFENSIVE,1));
    ok &= check("trusted_schema_off",setting(db,SQLITE_DBCONFIG_TRUSTED_SCHEMA,0) && scalar(db,"PRAGMA trusted_schema",0));
    ok &= check("extension_off",setting(db,SQLITE_DBCONFIG_ENABLE_LOAD_EXTENSION,0));
    ok &= check("sql_features",scalar(db,"SELECT json_valid('{}')",1) && scalar(db,"SELECT row_number() OVER ()",1) && sqlite3_exec(db,"CREATE TABLE probe(id INTEGER PRIMARY KEY) STRICT",NULL,NULL,NULL)==SQLITE_OK);
    ok &= check("int64_blob_binding",binding(db));
    ok &= check("close",sqlite3_close(db)==SQLITE_OK);
    puts(ok ? "RESULT=LOCAL_CAPABILITIES_PASS" : "RESULT=NOT_QUALIFIED");
    return ok ? 0 : 2;
}
