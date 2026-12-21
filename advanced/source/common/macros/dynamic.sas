/* Conditional macros are intentionally not expanded by the M1 analyzer. */
%macro month_tables(lib=hist,months=3);
 %local i suffix;
 %do i=1 %to &months.;
   %let suffix=%sysfunc(intnx(month,"&asof."d,-&i.),yymmn6.);
   %if %sysfunc(exist(&lib..activity_&suffix.)) %then %do;
     proc append base=work.rolling
       data=&lib..activity_&suffix. force;
     run;
   %end;
 %end;
%mend;
%macro dispatch(name=,n=2);
 %local i;
 %do i=1 %to &n.;
   %if %length(%superq(name)) %then %do;
     %put NOTE: route &&&name.&i;
   %end;
 %end;
%mend;
%macro segment_view(code);
 proc sql;
 create view work.seg_&code. as
 select cust_id,
        region,
        metric,
        segment
 from wrk.clean
 where segment="&code.";
 quit;
%mend;
%macro report_counts(ds=);
 %local observed;
 proc sql noprint;
 select count(*) into :observed trimmed
 from &ds.;
 quit;
 %if &observed. = 0 %then %put WARNING: empty population;
 %else %put NOTE: rows=&observed.;
%mend;
%macro pull_remote(enabled=N);
 %if &enabled.=Y %then %do;
 proc sql;
 connect to odbc as remote (dsn=LAB_READONLY);
 create table work.remote_check as
 select * from connection to remote
 (select cust_id, sum(nav) as remote_nav
  from positions
  group by cust_id);
 disconnect from remote;
 quit;
 %end;
%mend;
%macro rename_columns(ds=,prefix=);
 %local list;
 proc sql noprint;
 select cats(name,'=',"&prefix.",name)
 into :list separated by ' '
 from dictionary.columns
 where libname='WORK'
 and memname=upcase("&ds.")
 and name ne 'CUST_ID';
 quit;
 proc datasets library=work nolist;
 modify &ds.;
 rename &list.;
 quit;
%mend;
