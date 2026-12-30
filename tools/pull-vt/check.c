/* Parser checks only. No D-Bus, console access or actual VT change. */
#define main query_main
#include "controller.c"
#undef main

static bool accepts(const char *input)
{
    FILE *f = fmemopen((void *)input, strlen(input), "r");
    if (!f) abort();
    char name[64];
    bool ok = controller(f, name);
    if (ok && strcmp(name, ":1.42")) abort();
    fclose(f);
    return ok;
}

int main(void)
{
    if (!accepts("UID=1000\nCONTROLLER=:1.42\nSTATE=active\n")) abort();
    const char *bad[] = {
        "", "CONTROLLER=:1.42", "CONTROLLER=:1.\n", "CONTROLLER=\n",
        "CONTROLLER=org.sophia\n", "CONTROLLER=:1.42\nCONTROLLER=:1.42\n",
        "OTHERCONTROLLER=:1.42\n", "CONTROLLER=:1.42x\n", "CONTROLLER=:1.42 \n",
        "CONTROLLER=:1.12345678901234567890123456789012345678901234567890123456789012345\n"
    };
    for (unsigned i = 0; i < sizeof bad / sizeof bad[0]; ++i)
        if (accepts(bad[i])) abort();
    puts("PASS controller record and malformed inputs");
    return 0;
}
