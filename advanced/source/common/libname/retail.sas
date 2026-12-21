/* Public read-only libraries. Never share a WRK directory between campaigns. */
libname ods "/lab/data/ods" access=readonly;
libname ref "/lab/data/reference" access=readonly;
libname crm "/lab/data/crm" access=readonly;
libname dim "/lab/data/dim" access=readonly;
libname hist "/lab/data/history" access=readonly;
libname wrk "/lab/results/&campaign.";
%include "/lab/common/libname/formats.sas";
/* Session diagnostics and library-level metadata. */
proc sql;
 create table work.connected_libraries as
 select libname,
        engine,
        path,
        readonly
 from dictionary.libnames
 where libname in ('ODS','REF','CRM','DIM','HIST','WRK')
 order by libname;
 create table work.source_inventory as
 select libname,
        memname,
        memtype,
        nobs,
        nvar,
        crdate format=datetime20.,
        modate format=datetime20.
 from dictionary.tables
 where libname in ('ODS','REF','CRM','HIST')
 and memtype='DATA'
 order by libname,memname;
 create table work.identifier_types as
 select libname,
        memname,
        name,
        type,
        length,
        format,
        informat
 from dictionary.columns
 where libname in ('ODS','CRM','HIST')
 and upcase(name) in ('CUST_ID','ACCOUNT_ID')
 order by name,libname,memname;
quit;
proc freq data=work.identifier_types;
 tables name*type / missing;
run;
proc print data=work.connected_libraries noobs;
 var libname engine readonly;
run;
proc sort data=work.identifier_types out=work.key_definitions nodupkey;
 by name type length;
run;
proc sql;
 create table work.key_variants as
 select name,
        count(*) as variants
 from work.key_definitions
 group by name
 having calculated variants>1;
quit;
proc print data=work.key_variants noobs;
 var name variants;
run;
