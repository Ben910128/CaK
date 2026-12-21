/* 部门公共业务规则 */
%macro eligible;
    age >= 18 and balance >= &min_bal. and status = 'ACTIVE'
%mend;

%macro hygiene;
    proc sql;
        create table wrk.clean as
        select a.*
        from wrk.base a
        left join common.exclusion b on a.cust_id=b.cust_id
        where b.cust_id is null;
    quit;
%mend;

%macro unused;
    data work.unused; set ods.old; run;
%mend;
